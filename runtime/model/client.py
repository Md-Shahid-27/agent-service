"""The agent sends model requests here. Only the provider loads credentials."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from runtime.transport.correlation import job_metadata
from runtime.transport.grpc_local import channel, client, message
from settings import get_settings


class ModelClient:
    def __init__(self, connection):
        self._infer = client(connection, "Model/Complete")
        self._timeout = get_settings().agent.AGENT_TIMEOUT

    async def complete(
        self, messages: list[dict], tools: list[dict], *, agent_id: str, version: int
    ) -> dict[str, Any]:
        request = message(messages=json.dumps(messages), tools=json.dumps(tools))
        request.update({"agent_id": agent_id, "version": version})
        response = await self._infer(request, timeout=self._timeout, metadata=job_metadata())
        return json.loads(response["reply"])


@asynccontextmanager
async def connect_model() -> AsyncIterator[ModelClient]:
    async with channel("Model") as connection:
        yield ModelClient(connection)
