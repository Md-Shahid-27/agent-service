"""Checks around the agent loop. Invalid calls must fail before dispatch."""

import json
from collections.abc import Collection

from settings import get_settings


def validate_task(task: object) -> str:
    """Keep the original text, including significant whitespace in code."""
    max_chars = get_settings().agent.AGENT_MAX_TASK_CHARS
    if not isinstance(task, str) or not task.strip() or len(task) > max_chars:
        raise ValueError("Invalid task")
    return task


def check_steps(steps: int) -> None:
    """Check the number of tool calls already made before another model turn."""
    if type(steps) is not int or steps < 0:
        raise ValueError("Invalid step count")
    if steps >= get_settings().agent.AGENT_MAX_STEPS:
        raise RuntimeError("Step budget exhausted")


def select_call(calls: list, allowed: Collection[str]) -> dict | None:
    """Accept a final answer or one call from this turn's discovered tools."""
    if not isinstance(calls, list):
        raise ValueError("Expected a list of tool calls")
    if not calls:
        return None
    if len(calls) != 1 or not isinstance(calls[0], dict):
        raise ValueError("Expected one tool call")

    call = calls[0]
    if not isinstance(call.get("id"), str) or not call["id"]:
        raise ValueError("Missing tool call ID")
    function = call.get("function")
    if not isinstance(function, dict) or not isinstance(function.get("arguments"), str):
        raise ValueError("Invalid function call")
    name = function.get("name")
    if not isinstance(name, str) or name not in allowed:
        raise ValueError("Unknown tool")
    return call


def parse_arguments(raw: str) -> dict:
    """MCP requires a JSON object for tool arguments."""
    if not isinstance(raw, str):
        raise ValueError("Expected JSON arguments")
    arguments = json.loads(raw)
    if not isinstance(arguments, dict):
        raise ValueError("Expected an argument object")
    return arguments


def limit_output(text: str) -> str:
    """Bound the tool result included in the next model request."""
    if not isinstance(text, str):
        raise ValueError("Expected a text result")
    return text[: get_settings().agent.AGENT_TOOL_OUTPUT_CHARS]
