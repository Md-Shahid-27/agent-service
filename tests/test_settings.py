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
        settings.CONFIG.write_text("model:\n  OPENAI_TIMEOUT: 12\n")
        settings.defaults.cache_clear()
        self.addCleanup(settings.defaults.cache_clear)
        self.env = folder / ".env"

    def test_fresh_checkout_uses_example(self):
        settings.CONFIG.unlink()
        with patch.object(settings, "LOCAL_CONFIG", settings.CONFIG):
            self.assertEqual(settings.defaults().model.OPENAI_API_KEY_ENV, "OPENAI_API_KEY")

    def test_missing_explicit_config_fails(self):
        settings.CONFIG.unlink()
        os.environ["AGENT_CONFIG"] = str(settings.CONFIG)
        with self.assertRaises(FileNotFoundError):
            settings.defaults()

    def test_priority(self):
        self.env.write_text("OPENAI_API_KEY=example\nOPENAI_TIMEOUT=14\n")
        provider, ceiling = settings.model_options()
        self.assertEqual(ceiling, 2048)
        self.assertEqual(provider["timeout"], 14)
        self.assertEqual(provider["max_retries"], 0)
        self.assertNotIn("OPENAI_API_KEY", os.environ)
        os.environ.update(OPENAI_TIMEOUT="17", OPENAI_API_KEY="override")
        provider, ceiling = settings.model_options()
        self.assertEqual(provider["timeout"], 17)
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
        self.assertEqual(settings.model_options()[0]["timeout"], 12)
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

    def test_named_provider_yaml(self):
        settings.CONFIG.write_text("""model:
  ENABLE_DEFAULT_PROVIDER: false
  MODEL_PROVIDERS:
    - name: private
      base_url: https://model.example/v1
      api_key_env: PRIVATE_API_KEY
""")
        self.env.write_text("PRIVATE_API_KEY=example\n")
        profiles, ceiling = settings.provider_options()
        self.assertEqual(set(profiles), {"private"})
        self.assertEqual(profiles["private"]["api_key"], "example")
        self.assertEqual(profiles["private"]["base_url"], "https://model.example/v1")
        self.assertEqual(ceiling, 2048)
        self.assertNotIn("PRIVATE_API_KEY", os.environ)
        os.environ["AGENT_MAX_STEPS"] = "5"
        self.assertEqual(settings.get_settings().agent.AGENT_MAX_STEPS, 5)

    def test_profile_validation_and_env(self):
        import json

        profile = dict(name="local", base_url="http://127.0.0.1/v1", api_key_env="LOCAL_KEY")
        os.environ.update(
            OPENAI_API_KEY="default", LOCAL_KEY="other", MODEL_PROVIDERS=json.dumps([profile])
        )
        profiles, _ = settings.provider_options()
        self.assertEqual(profiles[""]["api_key"], "default")
        self.assertEqual(profiles["local"]["api_key"], "other")
        for invalid in [
            [profile, profile],
            [dict(profile, base_url="http://remote.example/")],
            [dict(profile, api_key="literal")],
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                os.environ["MODEL_PROVIDERS"] = json.dumps(invalid)
                settings.provider_options()
