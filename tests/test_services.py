"""Check agent and provider boundaries without a network or a guest."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import grpc

from runtime.agent.service import AgentService
from runtime.model.service import ModelService
from runtime.transport.grpc_local import message


class Aborted(Exception):
    """Abort a fake RPC in the same way as a real gRPC context."""


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_task_never_allocates_a_session(self):
        context = Mock(abort=AsyncMock(side_effect=Aborted))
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
        model = ModelService(provider, {"model": "example", "max_completion_tokens": 123})
        messages = [{"role": "user", "content": "hello"}]
        result = await model.complete(message(messages=json.dumps(messages), tools="[]"), Mock())
        self.assertEqual(json.loads(result["reply"]), {"content": "ok"})
        create.assert_awaited_once_with(
            model="example",
            max_completion_tokens=123,
            messages=messages,
        )

    async def test_provider_errors_are_private(self):
        provider = Mock()
        provider.chat.completions.create = AsyncMock(side_effect=ValueError("private details"))
        context = Mock(abort=AsyncMock(side_effect=Aborted))
        with self.assertRaises(Aborted):
            await ModelService(provider, {}).complete(message(messages="[]", tools="[]"), context)
        context.abort.assert_awaited_once_with(grpc.StatusCode.UNAVAILABLE, "Model request failed")
