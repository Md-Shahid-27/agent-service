"""Agent.Run RPC boundary. Validate before allocating a guest."""

import logging

import grpc

from runtime.agent.registry import resolve
from runtime.agent.session import run_session
from runtime.guardrails import validate_task
from runtime.model.client import ModelClient, connect_model
from runtime.transport.correlation import job_metadata, job_scope
from runtime.transport.grpc_local import message, serve


class AgentService:
    def __init__(self, model: ModelClient):
        self.model = model

    async def run(self, request, context):
        with job_scope() as job_id:
            context.set_trailing_metadata(job_metadata())
            return await self._run(request, context, job_id)

    async def _run(self, request, context, job_id: str):
        try:
            task = validate_task(dict(request).get("task"))
            revision = await resolve(dict(request))
            if len(task) > revision.config.max_task_chars:
                raise ValueError("Task exceeds agent limit")
        except grpc.aio.AioRpcError as error:
            await context.abort(error.code(), "Registry selection failed")
        except ValueError:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid task")
        try:
            answer = await run_session(task, self.model, revision)
            return message(
                answer=answer, agent_id=revision.agent_id, version=revision.version, job_id=job_id
            )
        except Exception:
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Agent session failed")


async def main() -> None:
    telemetry = logging.getLogger("runtime.agent.session")
    telemetry.addHandler(logging.StreamHandler())
    telemetry.setLevel(logging.INFO)
    telemetry.propagate = False
    async with connect_model() as model:
        service = AgentService(model)
        await serve("Agent", {"Run": service.run})
