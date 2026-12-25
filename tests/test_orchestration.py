"""Exercise the real graph with local stand-ins for MCP and model I/O."""

import unittest
from unittest.mock import AsyncMock

from mcp import ClientSession
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool

from runtime.orchestration import graph


def listing(name: str) -> ListToolsResult:
    return ListToolsResult(tools=[Tool(name=name, inputSchema={"type": "object"})])


def request(name: str) -> dict:
    return {
        "tool_calls": [
            {
                "id": "call-1",
                "type": "function",
                "function": {"name": name, "arguments": '{"item":"checkout"}'},
            }
        ]
    }


class OrchestrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = AsyncMock(spec=ClientSession)
        self.complete = AsyncMock()
        self.workflow = graph(self.session, self.complete)

    async def test_plan_refreshes_tools_and_links_result_to_call(self):
        self.session.list_tools.side_effect = [listing("read_health"), listing("read_errors")]
        self.session.call_tool.return_value = CallToolResult(
            content=[TextContent(type="text", text="healthy")]
        )
        self.complete.side_effect = [request("read_health"), {"content": "All good"}]

        result = await self.workflow.ainvoke({"messages": [], "steps": 0})

        self.session.call_tool.assert_awaited_once_with("read_health", {"item": "checkout"})
        history, tools = self.complete.await_args.args
        self.assertEqual(tools[0]["function"]["name"], "read_errors")
        self.assertEqual(
            history[-1], {"role": "tool", "tool_call_id": "call-1", "content": "healthy"}
        )
        self.assertEqual(result["steps"], 1)
        self.assertEqual(result["answer"], "All good")
        self.assertIsNone(result["pending"])

    async def test_rejects_tool_missing_from_latest_discovery(self):
        self.session.list_tools.return_value = listing("read_health")
        self.complete.return_value = request("disabled_tool")

        with self.assertRaises(ValueError):
            await self.workflow.ainvoke({"messages": [], "steps": 0})
        self.session.call_tool.assert_not_awaited()

    async def test_tool_errors_do_not_pass_private_details_to_model(self):
        self.session.list_tools.return_value = listing("read_health")
        self.session.call_tool.return_value = CallToolResult(
            isError=True, content=[TextContent(type="text", text="private traceback")]
        )
        self.complete.side_effect = [request("read_health"), {"content": "Unavailable"}]

        await self.workflow.ainvoke({"messages": [], "steps": 0})
        history, _ = self.complete.await_args.args
        self.assertEqual(history[-1]["content"], "Tool failed or denied")

    async def test_exhausted_budget_stops_before_any_io(self):
        with self.assertRaises(RuntimeError):
            await self.workflow.ainvoke({"messages": [], "steps": 100})
        self.session.list_tools.assert_not_awaited()
        self.complete.assert_not_awaited()

    async def test_tool_budget_allows_final_answer_and_rejects_extra_call(self):
        self.session.list_tools.return_value = listing("read_health")
        self.session.call_tool.return_value = CallToolResult(content=[], isError=True)
        workflow = graph(self.session, self.complete, max_tool_calls=1)
        self.complete.side_effect = [request("read_health"), {"content": "done"}]
        result = await workflow.ainvoke({"messages": [], "steps": 0})
        self.assertEqual(result["answer"], "done")
        self.assertEqual(self.complete.await_args.args[1], [])
        self.session.call_tool.assert_awaited_once()
        self.session.list_tools.assert_awaited_once()
        self.complete.side_effect = [request("read_health")]
        with self.assertRaises(ValueError):
            await workflow.ainvoke({"messages": [], "steps": 1})
        self.session.call_tool.assert_awaited_once()
