"""Submit one job to the running agent."""

from runtime.transport.grpc_local import channel, client, message
from settings import get_settings


async def submit(task: str, **selection: str) -> str:
    timeout = get_settings().session_deadline
    async with channel("Agent") as connection:
        run = client(connection, "Agent/Run")
        result = await run(message(task=task, **selection), timeout=timeout)
        return result["answer"]
