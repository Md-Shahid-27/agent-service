"""Resolve published configurations. No task-supplied overrides or local fallback."""

from registry_api.registry_pb2 import ResolveRequest, Revision
from registry_api.registry_pb2_grpc import AgentRegistryStub
from runtime.transport.grpc_local import channel


def published(revision: Revision) -> Revision:
    cfg = revision.config
    if revision.status != Revision.PUBLISHED or not all(
        (
            revision.agent_id,
            revision.version,
            cfg.model,
            cfg.system_prompt.strip(),
            cfg.max_steps,
            cfg.timeout_seconds,
            cfg.max_completion_tokens,
            cfg.max_task_chars,
            cfg.tool_output_chars,
        )
    ):
        raise ValueError("A complete published configuration is required")
    return revision


async def resolve(request: dict) -> Revision:
    selectors = {key: request[key] for key in ("agent_id", "system") if key in request}
    if set(request) - {"task", "system", "agent_id"} or len(selectors) != 1:
        raise ValueError("Choose either system or agent_id")
    if not all(isinstance(v, str) and v.strip() for v in selectors.values()):
        raise ValueError("Invalid agent selection")
    async with channel("Agent_Registry") as connection:
        stub = AgentRegistryStub(connection)
        return published(await stub.ResolveAgent(ResolveRequest(**selectors), timeout=5))


async def get_published_version(agent_id: str, version: int) -> Revision:
    """Pin provider calls to the original job revision even if a new one is published."""
    async with channel("Agent_Registry") as connection:
        stub = AgentRegistryStub(connection)
        request = ResolveRequest(agent_id=agent_id, version=version)
        return published(await stub.ResolveAgent(request, timeout=5))
