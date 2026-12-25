"""Model execution accepts a published revision reference, never provider overrides."""

import json

import grpc
from openai import AsyncOpenAI

from runtime.agent.registry import get_published_version
from runtime.transport.grpc_local import message, serve
from settings import model_options


class ModelService:
    def __init__(self, provider: AsyncOpenAI, token_ceiling: int):
        self.provider = provider
        self.token_ceiling = token_ceiling

    async def complete(self, request, context):
        if set(request) != {"messages", "tools", "agent_id", "version"}:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Expected an agent revision")
        version = request["version"]
        if (
            not isinstance(version, (int, float))
            or isinstance(version, bool)
            or not 1 <= version <= 4294967295
            or int(version) != version
            or not isinstance(request["agent_id"], str)
        ):
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid agent revision")
        try:
            revision = await get_published_version(request["agent_id"], int(version))
        except (ValueError, grpc.RpcError):
            await context.abort(
                grpc.StatusCode.FAILED_PRECONDITION, "Published revision unavailable"
            )
        cfg = revision.config
        options = {
            "model": cfg.model,
            "max_completion_tokens": min(cfg.max_completion_tokens, self.token_ceiling),
        }
        for field in ("temperature", "top_p", "seed", "presence_penalty", "frequency_penalty"):
            if cfg.HasField(field):
                options[field] = getattr(cfg, field)
        try:
            tools = json.loads(request["tools"])
            if tools:
                options.update(tools=tools, parallel_tool_calls=False)
            result = await self.provider.chat.completions.create(
                messages=json.loads(request["messages"]), **options
            )
            reply = result.choices[0].message
            return message(reply=reply.model_dump_json(exclude_none=True))
        except Exception:
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Model request failed")


async def main() -> None:
    options, token_ceiling = model_options()
    async with AsyncOpenAI(**options) as provider:
        service = ModelService(provider, token_ceiling)
        await serve("Model", {"Complete": service.complete})
