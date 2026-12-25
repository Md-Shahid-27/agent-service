"""Guardrail boundaries independent of LangGraph, gRPC and Firecracker."""

import os
import unittest
from unittest.mock import patch

from runtime.guardrails import (
    check_steps,
    limit_output,
    parse_arguments,
    select_call,
    validate_task,
)


class AgentPolicyTests(unittest.TestCase):
    @patch.dict(os.environ, AGENT_MAX_TASK_CHARS="5", AGENT_TOOL_OUTPUT_CHARS="3")
    def test_text_limits(self):
        self.assertEqual(validate_task("  abc"), "  abc")
        self.assertEqual(limit_output("abcde"), "abc")
        for task in ("", "   ", "abcdef", None):
            with self.subTest(task=task), self.assertRaises(ValueError):
                validate_task(task)

    @patch.dict(os.environ, AGENT_MAX_STEPS="2")
    def test_budget_checked_before_next_turn(self):
        check_steps(1)
        with self.assertRaises(RuntimeError):
            check_steps(2)
        with self.assertRaises(ValueError):
            check_steps(-1)

    def test_selection_uses_current_tool_catalog(self):
        call = {"id": "1", "function": {"name": "read_health", "arguments": "{}"}}
        allowed = {"read_health"}
        self.assertIsNone(select_call([], allowed))
        self.assertEqual(select_call([call], allowed), call)
        with self.assertRaises(ValueError):
            select_call([call], set())
        for calls in ([call, call], [{}], [None]):
            with self.subTest(calls=calls), self.assertRaises(ValueError):
                select_call(calls, allowed)

    def test_only_object_arguments(self):
        self.assertEqual(parse_arguments('{"item":"x"}'), {"item": "x"})
        for raw in ("[]", "null", "1", "{", None):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_arguments(raw)
