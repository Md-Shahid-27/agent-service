"""Check agent and provider boundaries without a network or a guest."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import grpc

from registry_api.registry_pb2 import Configuration, Revision
from runtime.agent.service import AgentService
from runtime.model.service import ModelService
from runtime.transport.grpc_local import message


class Aborted(Exception):
    """Abort a fake RPC in the same way as a real gRPC context."""


def selected():
    return Revision(
        agent_id="ops",
        version=3,
        status=Revision.PUBLISHED,
        config=Configuration(
            model="example", temperature=0, top_p=0.8, seed=0, max_completion_tokens=123
        ),
    )


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_task_never_allocates_a_session(self):
        context = Mock(
            invocation_metadata=Mock(return_value=()), abort=AsyncMock(side_effect=Aborted)
        )
        with patch("runtime.agent.service.run_session") as run:
            with self.assertRaises(Aborted):
                await AgentService(Mock()).run(message(task="  "), context)
            run.assert_not_awaited()
        context.abort.assert_awaited_once_with(grpc.StatusCode.INVALID_ARGUMENT, "Invalid task")

    async def test_model_rpc_serialization(self):
        provider = Mock()
        reply = Mock()
        reply.model_dump_json.return_value = '{"content":"ok"}'
        create = AsyncMock(return_value=SimpleNamespace(choices=[SimpleNamespace(message=reply)]))
        provider.chat.completions.create = create
        model = ModelService(provider, 512)
        messages = [{"role": "user", "content": "hello"}]
        with patch("runtime.model.service.get_published_version", return_value=selected()) as load:
            result = await model.complete(
                message(agent_id="ops", version=3, messages=json.dumps(messages), tools="[]"),
                Mock(invocation_metadata=Mock(return_value=())),
            )
            load.assert_awaited_once_with("ops", 3)
        self.assertEqual(json.loads(result["reply"]), {"content": "ok"})
        create.assert_awaited_once_with(
            model="example",
            max_completion_tokens=123,
            temperature=0,
            seed=0,
            top_p=0.8,
            messages=messages,
        )

    async def test_provider_errors_are_private(self):
        provider = Mock()
        provider.chat.completions.create = AsyncMock(side_effect=ValueError("private details"))
        context = Mock(
            invocation_metadata=Mock(return_value=()), abort=AsyncMock(side_effect=Aborted)
        )
        with (
            patch("runtime.model.service.get_published_version", return_value=selected()),
            self.assertRaises(Aborted),
        ):
            await ModelService(provider, 512).complete(
                message(agent_id="ops", version=3, messages="[]", tools="[]"), context
            )
        context.abort.assert_awaited_once_with(grpc.StatusCode.UNAVAILABLE, "Model request failed")

    async def test_named_provider_and_no_fallback(self):
        named, default = Mock(), Mock()
        reply = Mock()
        reply.model_dump_json.return_value = '{"content":"ok"}'
        named.chat.completions.create = AsyncMock(
            return_value=SimpleNamespace(choices=[SimpleNamespace(message=reply)])
        )
        model = ModelService({"": default, "other": named}, 100)
        req = message(agent_id="ops", version=3, messages="[]", tools="[]")
        rev = selected()
        rev.config.provider = "other"
        context = Mock(
            invocation_metadata=Mock(return_value=()), abort=AsyncMock(side_effect=Aborted)
        )
        with patch("runtime.model.service.get_published_version", return_value=rev):
            await model.complete(req, context)
            self.assertEqual(
                named.chat.completions.create.await_args.kwargs["max_completion_tokens"], 100
            )
            rev.config.provider = "missing"
            with self.assertRaises(Aborted):
                await model.complete(req, context)
        context.abort.assert_awaited_once_with(
            grpc.StatusCode.FAILED_PRECONDITION, "Provider unavailable"
        )
        named.chat.completions.create.assert_awaited_once()
        default.chat.completions.create.assert_not_called()
