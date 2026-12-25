"""Compatibility entry point for the standalone Docker and guest demo."""

from runtime.legacy.agent import ALLOWED, run, solve
from runtime.legacy.cli import main

__all__ = ["ALLOWED", "run", "solve", "main"]

if __name__ == "__main__":
    main()
