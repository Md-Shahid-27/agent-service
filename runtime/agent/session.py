"""Bind a job to one immutable configuration and enforce local ceilings."""

import asyncio
from functools import partial

from registry_api.registry_pb2 import Revision
from runtime.agent.mcp import open_tools
from runtime.model.client import ModelClient
from runtime.orchestration import graph
from settings import get_settings


async def run_session(task: str, model: ModelClient, revision: Revision | None = None) -> str:
    policy = get_settings().agent
    timeout = policy.AGENT_TIMEOUT
    steps = policy.AGENT_MAX_STEPS
    messages = [{"role": "system", "content": policy.AGENT_SYSTEM_PROMPT}]
    access = None
    complete = model.complete
    if revision is not None:
        cfg = revision.config
        timeout = min(timeout, cfg.timeout_seconds or timeout)
        steps = min(steps, cfg.max_steps or steps)
        messages.append({"role": "system", "content": cfg.system_prompt})
        access = {rule.server: set(rule.tools) for rule in cfg.access}
        if cfg.model:
            complete = partial(model.complete, model=cfg.model)
    messages.append({"role": "user", "content": task})
    async with asyncio.timeout(timeout), open_tools(access) as tools:
        workflow = graph(tools, complete, max_steps=steps)
        result = await workflow.ainvoke(
            {"messages": messages, "steps": 0}, config={"recursion_limit": 2 * steps + 3}
        )
        return result["answer"]
