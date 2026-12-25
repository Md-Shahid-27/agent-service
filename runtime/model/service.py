"""Model execution accepts a published revision reference, never provider overrides."""

import json
from contextlib import AsyncExitStack

import grpc
from openai import AsyncOpenAI

from runtime.agent.registry import get_published_version
from runtime.transport.correlation import job_scope
from runtime.transport.grpc_local import message, serve
from settings import provider_options


class ModelService:
    def __init__(self, provider: AsyncOpenAI | dict[str, AsyncOpenAI], token_ceiling: int):
        self.providers = provider if isinstance(provider, dict) else {"": provider}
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
            with job_scope(context.invocation_metadata()):
                revision = await get_published_version(request["agent_id"], int(version))
        except (ValueError, grpc.RpcError):
            await context.abort(
                grpc.StatusCode.FAILED_PRECONDITION, "Published revision unavailable"
            )
        cfg = revision.config
        provider = self.providers.get(cfg.provider)
        if provider is None:
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, "Provider unavailable")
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
            result = await provider.chat.completions.create(
                messages=json.loads(request["messages"]), **options
            )
            reply = result.choices[0].message
            return message(reply=reply.model_dump_json(exclude_none=True))
        except Exception:
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Model request failed")


async def main() -> None:
    profiles, token_ceiling = provider_options()
    async with AsyncExitStack() as stack:
        providers = {
            name: await stack.enter_async_context(AsyncOpenAI(**options))
            for name, options in profiles.items()
        }
        service = ModelService(providers, token_ceiling)
        await serve("Model", {"Complete": service.complete})
