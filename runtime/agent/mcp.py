"""One MCP client per configured server per agent job."""

import os
import re
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import yaml
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, ListToolsResult
from pydantic import Field, model_validator

from runtime.config.schema import Section
from settings import CONFIG, get_settings


class Endpoint(Section):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,30}$")
    url: str | None = None
    sandbox_capable: bool = True
    token_env: str | None = None
    command: str | None = None
    args: tuple[str, ...] = ()
    pass_env: tuple[str, ...] = ()
    allow: tuple[str, ...] = Field(min_length=1)
    prefix: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]*$")

    @model_validator(mode="after")
    def validate_transport(self):
        if bool(self.url) == bool(self.command):
            raise ValueError("Specify one MCP URL or executable")
        if self.url:
            parsed = urlsplit(self.url)
            local = parsed.hostname in {"127.0.0.1", "localhost", "::1"}
            if (
                not parsed.hostname
                or parsed.username is not None
                or parsed.fragment
                or not (parsed.scheme == "https" or (local and parsed.scheme == "http"))
            ):
                raise ValueError("MCP requires HTTPS or loopback HTTP")
            if self.args or self.pass_env:
                raise ValueError("Only stdio accepts args and pass_env")
        elif self.token_env or not Path(self.command).is_absolute():
            raise ValueError("Use an absolute stdio executable and pass_env")
        return self

    def public_name(self, name: str) -> str:
        prefix = self.prefix if self.prefix is not None else self.name + "__"
        result = prefix + name
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", result):
            raise ValueError(f"Unsupported model tool name from {self.name}")
        return result


class Connections(Section):
    servers: tuple[Endpoint, ...] = Field(min_length=1, max_length=16)


def load_servers() -> tuple[Endpoint, ...]:
    path = CONFIG.parent / get_settings().mcp.MCP_SERVERS_FILE
    config = Connections.model_validate(yaml.safe_load(path.read_text(encoding="utf8")))
    if len({s.name for s in config.servers}) != len(config.servers):
        raise ValueError("Duplicate MCP server name")
    return config.servers


@asynccontextmanager
async def connect(endpoint: Endpoint) -> AsyncIterator[ClientSession]:
    async with AsyncExitStack() as stack:
        if endpoint.url:
            headers = {}
            if endpoint.token_env:
                token = os.environ.get(endpoint.token_env, "").strip()
                if not token:
                    raise ValueError(f"Missing {endpoint.token_env} for {endpoint.name}")
                headers["Authorization"] = "Bearer " + token
            http = await stack.enter_async_context(
                httpx.AsyncClient(
                    headers=headers,
                    trust_env=False,
                    follow_redirects=False,
                    timeout=httpx.Timeout(get_settings().agent.AGENT_TIMEOUT, connect=10),
                )
            )
            reader, writer, _ = await stack.enter_async_context(
                streamable_http_client(endpoint.url, http_client=http)
            )
        else:
            params = StdioServerParameters(
                command=endpoint.command,
                args=list(endpoint.args),
                env={name: os.environ[name] for name in endpoint.pass_env},
            )
            reader, writer = await stack.enter_async_context(stdio_client(params))
        session = await stack.enter_async_context(ClientSession(reader, writer))
        await session.initialize()
        yield session


class ToolPool:
    """Expose a fresh, unambiguous tool list to the graph each turn."""

    def __init__(self, sessions: list[tuple[Endpoint, ClientSession]]):
        self.sessions = sessions
        self.calls = 0
        self.routes: dict[str, tuple[ClientSession, str]] = {}

    async def list_tools(self) -> ListToolsResult:
        self.routes.clear()
        routes = {}
        tools = []
        for endpoint, session in self.sessions:
            cursor = None
            for _ in range(32):
                page = await session.list_tools(cursor=cursor)
                for tool in page.tools:
                    if "*" not in endpoint.allow and tool.name not in endpoint.allow:
                        continue
                    name = endpoint.public_name(tool.name)
                    if name in routes or len(routes) >= 128:
                        raise ValueError("Duplicate tool name or too many tools")
                    routes[name] = (session, tool.name)
                    tools.append(tool.model_copy(update={"name": name}))
                cursor = page.nextCursor
                if not cursor:
                    break
            else:
                raise ValueError("MCP discovery page limit exceeded")
        self.routes = routes
        return ListToolsResult(tools=tools)

    async def call_tool(self, name: str, arguments: dict) -> CallToolResult:
        if name not in self.routes:
            raise ValueError("Tool unavailable")
        session, original = self.routes[name]
        self.calls += 1
        return await session.call_tool(original, arguments)


@asynccontextmanager
async def open_tools(
    access: dict[str, set[str]] | None = None, *, disable_sandbox: bool = False
) -> AsyncIterator[ToolPool]:
    async with AsyncExitStack() as stack:
        sessions = []
        endpoints = load_servers() if access is None or access else ()
        if access and not access.keys() <= {endpoint.name for endpoint in endpoints}:
            raise ValueError("Unconfigured MCP server")
        for endpoint in endpoints:
            if disable_sandbox and endpoint.sandbox_capable:
                continue
            if access is not None:
                selected = access.get(endpoint.name, set())
                if not selected:
                    continue
                if "*" in selected or (
                    "*" not in endpoint.allow and not selected.issubset(endpoint.allow)
                ):
                    raise ValueError("Tool outside worker allowlist")
                endpoint = endpoint.model_copy(update={"allow": tuple(selected)})
            session = await stack.enter_async_context(connect(endpoint))
            sessions.append((endpoint, session))
        yield ToolPool(sessions)
