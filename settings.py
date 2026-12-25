"""Typed host settings. Only model_options reads credentials or .env."""

import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from runtime.config.schema import (
    Agent,
    Legacy,
    Model,
    Rpc,
    Sandbox,
    Section,
    Services,
    Settings,
)

__all__ = [
    "Agent",
    "Legacy",
    "Model",
    "Rpc",
    "Sandbox",
    "Section",
    "Services",
    "Settings",
    "CONFIG",
    "defaults",
    "get_settings",
    "model_options",
]

ROOT = Path(__file__).resolve().parent
CONFIG = Path(os.getenv("AGENT_CONFIG", ROOT / "config.yaml")).resolve()


@lru_cache
def defaults():
    data = {}
    for path in dict.fromkeys([ROOT / "config.yaml", CONFIG]):
        with path.open(encoding="utf8") as source:
            document = yaml.safe_load(source)
        if not isinstance(document, dict):
            raise ValueError("Expected YAML settings sections")
        for section, values in document.items():
            if section not in Settings.model_fields or not isinstance(values, dict):
                raise ValueError(f"Invalid settings section {section}")
            if "OPENAI_API_KEY" in values:
                raise ValueError("Keep OPENAI_API_KEY outside YAML")
            data.setdefault(section, {}).update(values)
    return Settings.model_validate(data)


@lru_cache(maxsize=8)
def _merge(base: Settings, overrides: tuple) -> Settings:
    data = base.model_dump()
    for section, key, value in overrides:
        data[section][key] = value
    return Settings.model_validate(data)


def get_settings() -> Settings:
    base = defaults()
    overrides = tuple(
        (group, key, value)
        for group, section in base
        for key in type(section).model_fields
        if (value := os.getenv(key)) is not None
    )
    return _merge(base, overrides) if overrides else base


def model_options():
    from dotenv import dotenv_values

    local = dotenv_values(os.getenv("MODEL_ENV_FILE", CONFIG.with_name(".env")), interpolate=False)
    cfg = Model.model_validate(
        {k: os.environ.get(k, local.get(k, v)) for k, v in defaults().model.model_dump().items()}
    )
    secret = os.environ.get(cfg.OPENAI_API_KEY_ENV, local.get(cfg.OPENAI_API_KEY_ENV))
    if not secret or not secret.strip():
        raise ValueError(f"Missing model credential {cfg.OPENAI_API_KEY_ENV}")
    if not cfg.OPENAI_MODEL:
        raise ValueError("Missing OPENAI_MODEL")
    parsed = urlsplit(cfg.OPENAI_BASE_URL)
    loopback = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if (
        not parsed.hostname
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
        or not (parsed.scheme == "https" or (loopback and parsed.scheme == "http"))
    ):
        raise ValueError("Use HTTPS or a loopback HTTP endpoint for OPENAI_BASE_URL")
    provider = dict(
        api_key=secret.strip(),
        base_url=cfg.OPENAI_BASE_URL,
        timeout=cfg.OPENAI_TIMEOUT,
        max_retries=cfg.OPENAI_MAX_RETRIES,
    )
    return provider, dict(
        model=cfg.OPENAI_MODEL, max_completion_tokens=cfg.OPENAI_MAX_COMPLETION_TOKENS
    )


if __name__ == "__main__":
    get_settings()
    print("Configuration valid. Model credentials are checked by the model process.")
