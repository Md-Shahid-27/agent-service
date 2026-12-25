"""Standalone model loop with either a Docker file session or a supplied guest."""

import asyncio
from pathlib import Path

from mcp import ClientSession
from mcp.types import TextContent
from openai import AsyncOpenAI

from runtime.guardrails import limit_output, parse_arguments, select_call
from settings import get_settings, model_options

from . import vsock
from .docker import file_session, smoke_test

ALLOWED = frozenset({"list_files", "read_file", "write_file"})


def _guest_tools() -> list[dict]:
    schema = {
        "type": "object",
        "properties": {"code": {"type": "string"}},
        "required": ["code"],
        "additionalProperties": False,
    }
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": "Execute in disposable guest with shared /work. No network.",
                "parameters": schema,
            },
        }
        for name in vsock.TOOLS
    ]


async def _file_tools(session: ClientSession) -> list[dict]:
    listing = await session.list_tools()
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.inputSchema,
            },
        }
        for tool in listing.tools
        if tool.name in ALLOWED
    ]


async def solve(session: ClientSession | None, task: str | None, vm: str | None = None) -> str:
    if session is None and (not vm or task is None):
        raise ValueError("A file session is required")
    if task is None:
        return await smoke_test(session)

    tools = _guest_tools() if vm else await _file_tools(session)
    allowed = {spec["function"]["name"] for spec in tools}
    cfg = get_settings()
    messages = [
        {"role": "system", "content": cfg.legacy.LEGACY_SYSTEM_PROMPT},
        {"role": "user", "content": task},
    ]
    options, request = model_options()
    async with AsyncOpenAI(**options) as client:
        for _ in range(cfg.agent.AGENT_MAX_STEPS):
            response = await client.chat.completions.create(
                messages=messages, tools=tools, parallel_tool_calls=False, **request
            )
            reply = response.choices[0].message
            calls = [item.model_dump(exclude_none=True) for item in reply.tool_calls or []]
            call = select_call(calls, allowed)
            if call is None:
                return reply.content or ""

            messages.append({"role": "assistant", "tool_calls": [call]})
            name = call["function"]["name"]
            arguments = parse_arguments(call["function"]["arguments"])
            if vm:
                output = await vsock.invoke(vm, name, arguments)
            else:
                result = await session.call_tool(name, arguments)
                output = (
                    "Operation rejected"
                    if result.isError
                    else "\n".join(
                        part.text for part in result.content if isinstance(part, TextContent)
                    )
                )
            messages.append(
                {"role": "tool", "tool_call_id": call["id"], "content": limit_output(output)}
            )
    raise RuntimeError("Step limit reached")


async def run(task: str | None) -> str:
    """Smoke tests always use Docker, even if a guest socket is configured."""
    cfg = get_settings()
    vm = cfg.sandbox.FIRECRACKER_VSOCK
    if task is not None and vm:
        if not Path(vm).is_absolute():
            raise ValueError("Expected absolute vsock path")
        async with asyncio.timeout(cfg.agent.AGENT_TIMEOUT):
            return await solve(None, task, vm)
    async with file_session() as session:
        return await solve(session, task)
