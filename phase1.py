"""Compatibility entry point for the modular agent runtime."""

from runtime.agent.cli import cli
from runtime.agent.client import submit
from runtime.agent.mcp import open_tools as bridge
from runtime.agent.service import main
from runtime.orchestration import State, graph

__all__ = ["State", "bridge", "graph", "main", "submit"]

if __name__ == "__main__":
    cli()
