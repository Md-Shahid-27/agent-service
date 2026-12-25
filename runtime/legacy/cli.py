"""The legacy command retains --smoke and delegates jobs to the regular client."""

import asyncio
import sys

from runtime.agent.cli import cli

from .agent import run


def main() -> None:
    if sys.argv[1:] == ["--smoke"]:
        for _ in range(2):
            print(asyncio.run(run(None)))
    else:
        cli()
