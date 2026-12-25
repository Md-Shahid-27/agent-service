import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import settings


class Configuration(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch.object(settings, "CONFIG", folder / "config.yaml"))
        settings.CONFIG.write_text("model:\n  OPENAI_MODEL: from-yaml\n  OPENAI_TIMEOUT: 12\n")
        settings.defaults.cache_clear()
        self.addCleanup(settings.defaults.cache_clear)
        self.env = folder / ".env"

    def test_priority(self):
        self.env.write_text("OPENAI_API_KEY=example\nOPENAI_MODEL=from-file\n")
        provider, request = settings.model_options()
        self.assertEqual(request["model"], "from-file")
        self.assertEqual(provider["timeout"], 12)
        self.assertEqual(provider["max_retries"], 0)
        self.assertNotIn("OPENAI_API_KEY", os.environ)
        os.environ.update(OPENAI_MODEL="from-process", OPENAI_API_KEY="override")
        provider, request = settings.model_options()
        self.assertEqual(request["model"], "from-process")
        self.assertEqual(provider["api_key"], "override")

    def test_validation(self):
        with self.assertRaisesRegex(ValueError, "OPENAI_API_KEY"):
            settings.model_options()
        os.environ.update(
            OPENAI_API_KEY_ENV="CUSTOM_KEY",
            CUSTOM_KEY="example",
            OPENAI_BASE_URL="http://example.org/v1",
        )
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            settings.model_options()
        os.environ["OPENAI_BASE_URL"] = "http://localhost:8000/v1"
        self.assertEqual(settings.model_options()[1]["model"], "from-yaml")
        os.environ["OPENAI_MAX_COMPLETION_TOKENS"] = "0"
        with self.assertRaisesRegex(ValueError, "OPENAI_MAX_COMPLETION_TOKENS"):
            settings.model_options()

    def test_typed_overrides(self):
        os.environ.update(AGENT_MAX_STEPS="7", COMMAND_TIMEOUT="3")
        cfg = settings.get_settings()
        self.assertEqual(cfg.agent.AGENT_MAX_STEPS, 7)
        self.assertEqual(cfg.sandbox.COMMAND_TIMEOUT, 3)
        self.assertNotIn("OPENAI_API_KEY", cfg.model.model_dump())

    def test_invalid_configuration(self):
        for field, value in [
            ("COMMAND_TIMEOUT", "0"),
            ("COMMAND_MAX_BYTES", "16385"),
            ("AGENT_SOCKET", "run/model.sock"),
        ]:
            with self.subTest(field=field), patch.dict(os.environ, {field: value}):
                with self.assertRaises(ValueError):
                    settings.get_settings()

    def test_typo(self):
        settings.CONFIG.write_text("agent:\n  AGENT_MAX_STEP: 7\n")
        with self.assertRaisesRegex(ValueError, "AGENT_MAX_STEP"):
            settings.get_settings()
