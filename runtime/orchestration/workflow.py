"""Plan one action at a time, returning to the model after each MCP result."""

import json
from collections.abc import Awaitable, Callable
from typing import Any, NotRequired, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool

from runtime.guardrails import check_steps, limit_output, parse_arguments, select_call

Message = dict[str, Any]
Complete = Callable[[list[Message], list[dict[str, Any]]], Awaitable[Message]]


class State(TypedDict):
    """Start with the conversation and zero steps. Nodes publish partial updates."""

    messages: list[Message]
    steps: int
    pending: NotRequired[dict[str, Any] | None]
    answer: NotRequired[str]


def _function_spec(tool: Tool) -> dict[str, Any]:
    """Translate the MCP schema to the model's function calling format."""
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.inputSchema,
        },
    }


class ToolSession(Protocol):
    async def list_tools(self) -> ListToolsResult: ...
    async def call_tool(self, name: str, arguments: dict) -> CallToolResult: ...


def graph(
    session: ToolSession,
    complete: Complete,
    *,
    max_steps: int | None = None,
    max_tool_calls: int | None = None,
    output_limit: int | None = None,
) -> CompiledStateGraph:
    """Bind one session and model client to the plan → execute loop."""

    async def plan(state: State) -> dict[str, Any]:
        check_steps(state["steps"])
        if max_steps is not None and state["steps"] >= max_steps:
            raise RuntimeError("Agent step budget exhausted")
        # A registry entry may have been added or disabled since the last step.
        available = {}
        if max_tool_calls is None or state["steps"] < max_tool_calls:
            listing = await session.list_tools()
            available = {tool.name: _function_spec(tool) for tool in listing.tools}
        reply = await complete(state["messages"], list(available.values()))
        call = select_call(reply.get("tool_calls") or [], available.keys())
        if call is None:
            return {"answer": reply.get("content") or "", "pending": None}

        assistant_message = {"role": "assistant", "tool_calls": [call]}
        return {
            "pending": call,
            "steps": state["steps"] + 1,
            "messages": [*state["messages"], assistant_message],
        }

    async def execute(state: State) -> dict[str, Any]:
        call = state.get("pending")
        if call is None:
            raise RuntimeError("Execution requires a pending tool call")

        if max_tool_calls is not None and state["steps"] > max_tool_calls:
            raise RuntimeError("Tool call budget exhausted")

        function = call["function"]
        arguments = parse_arguments(function["arguments"])
        result = await session.call_tool(function["name"], arguments)
        output = "Tool failed or denied"
        if not result.isError:
            texts = [part.text for part in result.content if isinstance(part, TextContent)]
            if texts:
                output = "\n".join(texts)
            elif result.structuredContent is not None:
                output = json.dumps(result.structuredContent, ensure_ascii=False)

        tool_message = {
            "role": "tool",
            "tool_call_id": call["id"],
            "content": limit_output(output[:output_limit]),
        }
        return {"pending": None, "messages": [*state["messages"], tool_message]}

    def route(state: State) -> str:
        return "execute" if state.get("pending") is not None else END

    builder = StateGraph(State)
    builder.add_node("plan", plan)
    builder.add_node("execute", execute)
    builder.add_edge(START, "plan")
    builder.add_conditional_edges("plan", route)
    builder.add_edge("execute", "plan")
    return builder.compile()
