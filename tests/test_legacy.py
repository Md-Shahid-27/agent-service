"""Legacy CLI contracts without a live model, Docker daemon or guest."""

import os
import unittest
from unittest.mock import AsyncMock, patch

from mcp import ClientSession
from mcp.types import CallToolResult, TextContent

import agent
from runtime.legacy import docker


class LegacyTests(unittest.IsolatedAsyncioTestCase):
    async def test_cleanup_after_mcp_failure(self):
        with (
            patch.object(docker, "_check_daemon"),
            patch.object(docker, "stdio_client", side_effect=RuntimeError("MCP failed")) as start,
            patch.object(docker.subprocess, "run") as cleanup,
        ):
            with self.assertRaisesRegex(RuntimeError, "MCP failed"):
                async with docker.file_session():
                    self.fail("Session should not start")

        params = start.call_args.args[0]
        self.assertIn("--network=none", params.args)
        self.assertIn("--read-only", params.args)
        self.assertIn("--cap-drop=ALL", params.args)
        self.assertNotIn("OPENAI_API_KEY", params.env)
        name = params.args[params.args.index("--name") + 1]
        self.assertEqual(cleanup.call_args.args[0], ["docker", "rm", "-f", name])

    async def test_explicit_guest_skips_docker(self):
        with (
            patch.dict(os.environ, FIRECRACKER_VSOCK="/tmp/guest.sock"),
            patch("runtime.legacy.agent.solve", return_value="done") as solve,
            patch("runtime.legacy.agent.file_session") as docker_session,
        ):
            self.assertEqual(await agent.run("task"), "done")
            solve.assert_awaited_once_with(None, "task", "/tmp/guest.sock")
            docker_session.assert_not_called()

    async def test_smoke_check_requires_denial_of_absolute_paths(self):
        for denied in (True, False):
            with self.subTest(denied=denied):
                session = AsyncMock(spec=ClientSession)
                session.call_tool.side_effect = [
                    CallToolResult(content=[]),
                    CallToolResult(content=[]),
                    CallToolResult(content=[TextContent(type="text", text="ok")]),
                    CallToolResult(content=[], isError=denied),
                ]
                if denied:
                    self.assertEqual(await agent.solve(session, None), "Smoke test passed")
                else:
                    with self.assertRaisesRegex(RuntimeError, "Absolute path"):
                        await agent.solve(session, None)
