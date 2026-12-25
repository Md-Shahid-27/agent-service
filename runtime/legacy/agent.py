"""Keep Docker smoke diagnostics, route actual jobs through Agent.Run."""

from runtime.agent.client import submit

from .docker import file_session, smoke_test


async def run(task: str | None, **selection) -> str:
    if task is not None:
        if not selection:
            raise ValueError("An agent_id or system is required")
        return await submit(task, **selection)
    async with file_session() as session:
        return await smoke_test(session)
