import os
import unittest
from unittest.mock import AsyncMock, Mock, patch

from registry_api.registry_pb2 import Configuration, Revision
from runtime.agent.mcp import open_tools
from runtime.agent.registry import get_published_version, resolve
from runtime.agent.session import run_session
from runtime.model.service import ModelService
from runtime.transport.grpc_local import message


class ProfileTests(unittest.IsolatedAsyncioTestCase):
    async def test_selectors(self):
        with patch.dict(os.environ, REQUIRE_REGISTRY="false"):
            with self.assertRaises(ValueError):
                await resolve({"task": "test"})
        with self.assertRaises(ValueError):
            await resolve({"agent_id": "a", "system": "b"})

    async def test_reject_mismatched_registry_responses(self):
        revision = Revision(
            agent_id="ops",
            version=4,
            status=Revision.PUBLISHED,
            config=Configuration(
                model="test",
                system_prompt="hello",
                max_steps=1,
                timeout_seconds=2,
                max_completion_tokens=100,
                max_task_chars=200,
                tool_output_chars=100,
            ),
        )
        with (
            patch("runtime.agent.registry.channel"),
            patch("runtime.agent.registry.AgentRegistryStub") as stub,
        ):
            stub.return_value.ResolveAgent = AsyncMock(return_value=revision)
            with self.assertRaisesRegex(ValueError, "different agent"):
                await resolve({"agent_id": "other"})
            with self.assertRaisesRegex(ValueError, "different version"):
                await get_published_version("ops", 3)
            with self.assertRaisesRegex(ValueError, "explicit"):
                await get_published_version("ops", 0)
            self.assertEqual(await get_published_version("ops", 4), revision)
            self.assertEqual(await resolve({"system": "billing"}), revision)

    async def test_no_access_has_no_tools(self):
        model = Mock(complete=AsyncMock(return_value={"content": "done"}))
        profile = Revision(
            agent_id="test",
            version=1,
            status=Revision.PUBLISHED,
            config=Configuration(
                system_prompt="Selected prompt",
                model="example",
                max_steps=4,
                max_task_chars=200,
                tool_output_chars=300,
                timeout_seconds=5,
                max_completion_tokens=100,
            ),
        )
        with patch("runtime.agent.mcp.load_servers", side_effect=AssertionError):
            self.assertEqual(await run_session("task", model, profile), "done")
        args = model.complete.await_args
        self.assertEqual(args.args[1], [])
        self.assertEqual(args.args[0][0]["content"], "Selected prompt")
        self.assertEqual(args.kwargs, {"agent_id": "test", "version": 1})

    async def test_unknown_server_fails_closed(self):
        with self.assertRaises(ValueError):
            async with open_tools({"missing": {"search"}}):
                self.fail("unknown server")

    async def test_unknown_model_rejected(self):
        provider = Mock()
        context = Mock(abort=AsyncMock(side_effect=PermissionError))
        with self.assertRaises(PermissionError):
            await ModelService(provider, 512).complete(message(model="other"), context)
        provider.chat.completions.create.assert_not_called()

    async def test_agent_and_model_resolve_the_same_revision(self):
        import asyncio
        import json
        import tempfile
        from types import SimpleNamespace

        import grpc

        from registry_api.registry_pb2_grpc import add_AgentRegistryServicer_to_server
        from runtime.agent.service import AgentService
        from runtime.model.client import connect_model
        from runtime.transport.grpc_local import serve

        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                AGENT_REGISTRY_SOCKET=folder + "/registry",
                MODEL_SOCKET=folder + "/model",
            )
        )
        revision = Revision(
            agent_id="ops",
            version=4,
            status=Revision.PUBLISHED,
            config=Configuration(
                system_prompt="Published prompt",
                model="example",
                temperature=0,
                seed=42,
                max_steps=3,
                timeout_seconds=10,
                max_completion_tokens=128,
                max_task_chars=500,
                tool_output_chars=100,
            ),
        )
        registry = Mock()
        ids = []

        async def lookup(request, context):
            ids.append(dict(context.invocation_metadata()).get("x-job-id"))
            return revision

        registry.ResolveAgent = AsyncMock(side_effect=lookup)
        server = grpc.aio.server()
        add_AgentRegistryServicer_to_server(registry, server)
        server.add_insecure_port("unix:" + folder + "/registry")
        await server.start()
        self.addAsyncCleanup(server.stop, 0)

        provider = Mock()
        reply = Mock()
        reply.model_dump_json.return_value = json.dumps({"content": "ready"})
        create = AsyncMock(return_value=SimpleNamespace(choices=[SimpleNamespace(message=reply)]))
        provider.chat.completions.create = create
        task = asyncio.create_task(
            serve("Model", {"Complete": ModelService(provider, 2048).complete})
        )
        try:
            from pathlib import Path

            async with asyncio.timeout(5):
                while not Path(folder + "/model").exists():
                    await asyncio.sleep(0.02)
            async with connect_model() as model:
                result = await AgentService(model).run(
                    message(system="billing", task="hello"), Mock()
                )
            self.assertEqual(result["answer"], "ready")
            self.assertRegex(result["job_id"], "^[a-f0-9]{32}$")
            self.assertEqual(ids, [result["job_id"]] * 2)
            self.assertEqual(registry.ResolveAgent.await_args_list[0].args[0].system, "billing")
            self.assertEqual(registry.ResolveAgent.await_args_list[1].args[0].version, 4)
            options = create.await_args.kwargs
            self.assertEqual(options["model"], "example")
            self.assertEqual(options["messages"][0]["content"], "Published prompt")
            self.assertEqual(options["temperature"], 0)
            self.assertEqual(options["seed"], 42)
            self.assertEqual(options["max_completion_tokens"], 128)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_explicit_zero_tool_budget_no_io_and_private_telemetry(self):
        import json

        profile = Revision(
            agent_id="test",
            version=1,
            status=Revision.PUBLISHED,
            config=Configuration(
                system_prompt="hidden prompt",
                model="example",
                max_steps=4,
                max_task_chars=200,
                tool_output_chars=300,
                timeout_seconds=5,
                max_completion_tokens=100,
                max_tool_calls=0,
            ),
        )
        profile.config.access.add(server="workspace", tools=["run_python"])
        model = Mock(complete=AsyncMock(return_value={"content": "private result"}))
        with (
            patch("runtime.agent.mcp.load_servers", side_effect=AssertionError),
            self.assertLogs("runtime.agent.session", level="INFO") as logs,
        ):
            await run_session("secret task", model, profile)
        self.assertEqual(model.complete.await_args.args[1], [])
        self.assertEqual(len(logs.records), 2)
        event = json.loads(logs.records[-1].getMessage())
        self.assertEqual(event["job_id"], json.loads(logs.records[0].getMessage())["job_id"])
        self.assertEqual(event["steps"], 0)
        self.assertEqual(event["outcome"], "ok")
        for value in ("private result", "secret task", "hidden prompt", "run_python"):
            self.assertNotIn(value, str(logs.output))
