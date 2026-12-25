"""Execute one published revision within deployment safety ceilings."""

import asyncio
import json
import logging
import time
from functools import partial
from uuid import uuid4

from registry_api.registry_pb2 import Revision
from runtime.agent.mcp import open_tools
from runtime.agent.registry import published
from runtime.model.client import ModelClient
from runtime.orchestration import graph
from runtime.transport.correlation import current_job_id
from settings import get_settings

logger = logging.getLogger(__name__)


async def run_session(task: str, model: ModelClient, revision: Revision) -> str:
    cfg = published(revision).config
    policy = get_settings().agent
    timeout = min(policy.AGENT_TIMEOUT, cfg.timeout_seconds)
    steps = min(policy.AGENT_MAX_STEPS, cfg.max_steps)
    limit = cfg.max_tool_calls if cfg.HasField("max_tool_calls") else None
    messages = [
        {"role": "system", "content": cfg.system_prompt},
        {"role": "user", "content": task},
    ]
    access = {rule.server: set(rule.tools) for rule in cfg.access} if limit != 0 else {}
    complete = partial(model.complete, agent_id=revision.agent_id, version=revision.version)
    session = {
        "job_id": current_job_id() or uuid4().hex,
        "agent_id": revision.agent_id,
        "version": revision.version,
    }
    logger.info(json.dumps({"event": "session_started", **session}))
    started = time.monotonic()
    tools = None
    outcome = "failed"
    try:
        async with (
            asyncio.timeout(timeout),
            open_tools(access, disable_sandbox=cfg.disable_sandbox) as tools,
        ):
            workflow = graph(
                tools,
                complete,
                max_steps=steps,
                max_tool_calls=limit,
                output_limit=cfg.tool_output_chars,
            )
            result = await workflow.ainvoke(
                {"messages": messages, "steps": 0}, config={"recursion_limit": 2 * steps + 3}
            )
            answer = result["answer"]
        outcome = "ok"
        return answer
    except TimeoutError:
        outcome = "timeout"
        raise
    except asyncio.CancelledError:
        outcome = "cancelled"
        raise
    finally:
        logger.info(
            json.dumps(
                {
                    "event": "session_finished",
                    **session,
                    "outcome": outcome,
                    "duration_ms": round((time.monotonic() - started) * 1000),
                    "steps": tools.calls if tools is not None else 0,
                }
            )
        )
