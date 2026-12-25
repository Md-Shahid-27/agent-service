"""Resolve one published configuration before starting a job."""

from registry_api.registry_pb2 import ResolveRequest, Revision
from registry_api.registry_pb2_grpc import AgentRegistryStub
from runtime.transport.grpc_local import channel
from settings import get_settings


async def resolve(request: dict) -> Revision | None:
    selectors = {key: request[key] for key in ("agent_id", "system") if key in request}
    if set(request) - {"task", "system", "agent_id"} or len(selectors) > 1:
        raise ValueError("Choose either system or agent_id")
    if not selectors:
        if get_settings().agent.REQUIRE_REGISTRY:
            raise ValueError("Agent selection required")
        return None
    if not all(isinstance(v, str) and v.strip() for v in selectors.values()):
        raise ValueError("Invalid agent selection")
    async with channel("Agent_Registry") as connection:
        stub = AgentRegistryStub(connection)
        revision = await stub.ResolveAgent(ResolveRequest(**selectors), timeout=5)
    if revision.status != Revision.PUBLISHED or not revision.HasField("config"):
        raise ValueError("Unpublished configuration")
    return revision
