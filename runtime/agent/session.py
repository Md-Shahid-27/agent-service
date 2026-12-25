"""Execute one published revision within deployment safety ceilings."""

import asyncio
from functools import partial

from registry_api.registry_pb2 import Revision
from runtime.agent.mcp import open_tools
from runtime.agent.registry import published
from runtime.model.client import ModelClient
from runtime.orchestration import graph
from settings import get_settings


async def run_session(task: str, model: ModelClient, revision: Revision) -> str:
    cfg = published(revision).config
    policy = get_settings().agent
    timeout = min(policy.AGENT_TIMEOUT, cfg.timeout_seconds)
    steps = min(policy.AGENT_MAX_STEPS, cfg.max_steps)
    messages = [
        {"role": "system", "content": cfg.system_prompt},
        {"role": "user", "content": task},
    ]
    access = {rule.server: set(rule.tools) for rule in cfg.access}
    complete = partial(model.complete, agent_id=revision.agent_id, version=revision.version)
    async with asyncio.timeout(timeout), open_tools(access) as tools:
        workflow = graph(tools, complete, max_steps=steps, output_limit=cfg.tool_output_chars)
        result = await workflow.ainvoke(
            {"messages": messages, "steps": 0}, config={"recursion_limit": 2 * steps + 3}
        )
        return result["answer"]
