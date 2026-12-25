import os
import unittest
from unittest.mock import AsyncMock, Mock, patch

from registry_api.registry_pb2 import Configuration, Revision
from runtime.agent.mcp import open_tools
from runtime.agent.registry import resolve
from runtime.agent.session import run_session
from runtime.model.service import ModelService
from runtime.transport.grpc_local import message


class ProfileTests(unittest.IsolatedAsyncioTestCase):
    async def test_selectors(self):
        with patch.dict(os.environ, REQUIRE_REGISTRY="true"):
            with self.assertRaises(ValueError):
                await resolve({"task": "test"})
        with self.assertRaises(ValueError):
            await resolve({"agent_id": "a", "system": "b"})

    async def test_no_access_has_no_tools(self):
        model = Mock(complete=AsyncMock(return_value={"content": "done"}))
        profile = Revision(
            agent_id="test",
            version=1,
            status=Revision.PUBLISHED,
            config=Configuration(system_prompt="Selected prompt", model="example"),
        )
        with patch("runtime.agent.mcp.load_servers", side_effect=AssertionError):
            self.assertEqual(await run_session("task", model, profile), "done")
        args = model.complete.await_args
        self.assertEqual(args.args[1], [])
        self.assertEqual(args.args[0][1]["content"], "Selected prompt")
        self.assertEqual(args.kwargs["model"], "example")

    async def test_unknown_server_fails_closed(self):
        with self.assertRaises(ValueError):
            async with open_tools({"missing": {"search"}}):
                self.fail("unknown server")

    async def test_unknown_model_rejected(self):
        provider = Mock()
        context = Mock(abort=AsyncMock(side_effect=PermissionError))
        with self.assertRaises(PermissionError):
            await ModelService(provider, {"model": "allowed"}).complete(
                message(model="other"), context
            )
        provider.chat.completions.create.assert_not_called()
