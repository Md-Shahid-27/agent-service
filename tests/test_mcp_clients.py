"""Verify endpoint permissions, name isolation and an actual external stdio server."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from mcp.types import ListToolsResult, Tool

from runtime.agent.mcp import Endpoint, ToolPool, open_tools


def page(name, cursor=None):
    return ListToolsResult(
        tools=[Tool(name=name, inputSchema={"type": "object"})], nextCursor=cursor
    )


class MultiServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_external_stdio_only(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "demo.py"
            script.write_text("""from mcp.server.fastmcp import FastMCP
app = FastMCP("demo")
@app.tool()
def greet(person:str)->str:
    return "Hello "+person
@app.tool()
def hidden()->str:
    return "hidden"
app.run(transport="stdio")
""")
            config = Path(folder) / "servers.yaml"
            config.write_text(f"""servers:
  - name: example
    command: '{sys.executable}'
    args: ['{script}']
    allow: [greet]
""")
            with patch.dict(os.environ, MCP_SERVERS_FILE=str(config)):
                async with open_tools() as pool:
                    self.assertEqual(
                        [t.name for t in (await pool.list_tools()).tools], ["example__greet"]
                    )
                    result = await pool.call_tool("example__greet", {"person": "Ada"})
                    self.assertEqual(result.content[0].text, "Hello Ada")
                    with self.assertRaises(ValueError):
                        await pool.call_tool("example__hidden", {})

    async def test_namespaces_and_pagination(self):
        first, second = AsyncMock(), AsyncMock()
        first.list_tools.side_effect = [page("ignored", "more"), page("search")]
        second.list_tools.return_value = page("search")
        pool = ToolPool(
            [
                (Endpoint(name=name, url="https://example.org/mcp", allow=["search"]), session)
                for name, session in [("one", first), ("two", second)]
            ]
        )
        self.assertEqual(
            [t.name for t in (await pool.list_tools()).tools], ["one__search", "two__search"]
        )
        await pool.call_tool("two__search", {"q": "ok"})
        first.call_tool.assert_not_awaited()
        second.call_tool.assert_awaited_once_with("search", {"q": "ok"})

    async def test_collision_rejects_stale_route(self):
        endpoint = Endpoint(name="one", url="https://example.org/mcp", allow=["*"])
        session = AsyncMock()
        session.list_tools.return_value = page("search")
        pool = ToolPool([(endpoint, session)])
        await pool.list_tools()
        pool.sessions.append((endpoint, session))
        with self.assertRaises(ValueError):
            await pool.list_tools()
        with self.assertRaises(ValueError):
            await pool.call_tool("one__search", {})

    def test_disallow_plaintext_remote(self):
        with self.assertRaises(ValueError):
            Endpoint(name="remote", url="http://example.org/mcp", allow=["*"])

    async def test_sandbox_disabled_skips_unclassified_and_sandbox_servers(self):
        from contextlib import asynccontextmanager

        endpoints = (
            Endpoint(
                name="workspace",
                url="https://sandbox.example/mcp",
                allow=["*"],
                sandbox_capable=True,
            ),
            Endpoint(name="legacy", url="https://legacy.example/mcp", allow=["*"]),
            Endpoint(
                name="read", url="https://read.example/mcp", allow=["search"], sandbox_capable=False
            ),
        )
        connected = []

        @asynccontextmanager
        async def fake_connect(endpoint):
            connected.append(endpoint.name)
            session = AsyncMock()
            session.list_tools.return_value = page("search")
            yield session

        access = {s.name: {"search"} for s in endpoints}
        with (
            patch("runtime.agent.mcp.load_servers", return_value=endpoints),
            patch("runtime.agent.mcp.connect", fake_connect),
        ):
            async with open_tools(access, disable_sandbox=True) as pool:
                self.assertEqual(connected, ["read"])
                self.assertEqual(
                    [t.name for t in (await pool.list_tools()).tools], ["read__search"]
                )
