"""Agent.Run RPC boundary. Validate before allocating a guest."""

import grpc

from runtime.agent.registry import resolve
from runtime.agent.session import run_session
from runtime.guardrails import validate_task
from runtime.model.client import ModelClient, connect_model
from runtime.transport.grpc_local import message, serve


class AgentService:
    def __init__(self, model: ModelClient):
        self.model = model

    async def run(self, request, context):
        try:
            task = validate_task(dict(request).get("task"))
            revision = await resolve(dict(request))
        except grpc.aio.AioRpcError as error:
            await context.abort(error.code(), "Registry selection failed")
        except ValueError:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid task")
        try:
            answer = await run_session(task, self.model, revision)
            if revision is not None:
                return message(answer=answer, agent_id=revision.agent_id, version=revision.version)
            return message(answer=answer)
        except Exception:
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Agent session failed")


async def main() -> None:
    async with connect_model() as model:
        service = AgentService(model)
        await serve("Agent", {"Run": service.run})
