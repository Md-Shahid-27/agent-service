"""Read one task from stdin or check two independent Docker sessions."""

import asyncio
import json
import sys

from runtime.guardrails import validate_task
from settings import get_settings

from .agent import run


def main() -> None:
    if sys.argv[1:] == ["--smoke"]:
        for _ in range(2):
            print(asyncio.run(run(None)))
        return

    limit = get_settings().agent.AGENT_MAX_TASK_CHARS
    try:
        task = validate_task(sys.stdin.read(limit + 1))
    except ValueError:
        sys.exit(f"Provide 1–{limit} characters via stdin")
    print(json.dumps(asyncio.run(run(task))))
