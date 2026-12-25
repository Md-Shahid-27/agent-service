"""Agent CLI with a compatibility option for Docker smoke checks."""

from runtime.legacy.agent import run
from runtime.legacy.cli import main

__all__ = ["run", "main"]

if __name__ == "__main__":
    main()
