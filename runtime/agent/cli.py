"""Start the agent with --serve or submit a task from stdin."""

import argparse
import asyncio
import json
import sys

from runtime.agent.client import submit
from settings import get_settings


def cli() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", action="store_true", help="start the Agent gRPC service")
    selector = parser.add_mutually_exclusive_group()
    selector.add_argument("--system")
    selector.add_argument("--agent-id")
    args = parser.parse_args()
    if args.serve and (args.system or args.agent_id):
        parser.error("Selectors are only for submitting a job")
    if not args.serve and not (args.system or args.agent_id):
        parser.error("Provide --system or --agent-id")
    if args.serve:
        from runtime.agent.service import main

        asyncio.run(main())
    else:
        task = sys.stdin.read(get_settings().agent.AGENT_MAX_TASK_CHARS + 1)
        selection = {
            k: v for k, v in vars(args).items() if k in ("system", "agent_id") and v is not None
        }
        print(json.dumps(asyncio.run(submit(task, **selection))))
