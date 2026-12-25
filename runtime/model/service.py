"""Provider adapter for the Model.Complete RPC."""

import json

import grpc
from openai import AsyncOpenAI

from runtime.transport.grpc_local import message, serve
from settings import get_settings, model_options


class ModelService:
    def __init__(self, provider: AsyncOpenAI, options: dict):
        self.provider = provider
        self.options = options
        configured = get_settings().model.OPENAI_ALLOWED_MODELS
        self.allowed = {name.strip() for name in configured.split(",") if name.strip()}
        self.allowed.add(options.get("model"))

    async def complete(self, request, context):
        options = self.options.copy()
        if "model" in request:
            model = request["model"]
            if not isinstance(model, str) or model not in self.allowed:
                await context.abort(grpc.StatusCode.PERMISSION_DENIED, "Model not allowed")
            options["model"] = model
        try:
            tools = json.loads(request["tools"])
            if tools:
                options.update(tools=tools, parallel_tool_calls=False)
            result = await self.provider.chat.completions.create(
                messages=json.loads(request["messages"]),
                **options,
            )
            reply = result.choices[0].message
            return message(reply=reply.model_dump_json(exclude_none=True))
        except Exception:
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Model request failed")


async def main() -> None:
    options, request = model_options()
    async with AsyncOpenAI(**options) as provider:
        service = ModelService(provider, request)
        await serve("Model", {"Complete": service.complete})
