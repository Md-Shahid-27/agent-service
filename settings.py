"""Typed host settings. Only model process helpers read credentials or .env."""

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
    "provider_options",
]

ROOT = Path(__file__).resolve().parent
EXAMPLE_CONFIG = ROOT / "config.example.yaml"
LOCAL_CONFIG = ROOT / "config.yaml"
CONFIG = Path(os.getenv("AGENT_CONFIG", LOCAL_CONFIG)).resolve()


def config_paths():
    """Load tracked defaults, then the selected private overrides if present."""
    yield EXAMPLE_CONFIG
    if CONFIG == EXAMPLE_CONFIG:
        return
    if CONFIG == LOCAL_CONFIG and not os.getenv("AGENT_CONFIG") and not CONFIG.exists():
        return
    yield CONFIG


@lru_cache
def defaults():
    data = {}
    for path in config_paths():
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


def _endpoint_options(cfg: Model, local: dict, url: str, key_env: str) -> dict:
    parsed = urlsplit(url)
    loopback = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if (
        not parsed.hostname
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
        or not (parsed.scheme == "https" or (loopback and parsed.scheme == "http"))
    ):
        raise ValueError("Use HTTPS or a loopback HTTP endpoint for provider base URL")
    secret = os.environ.get(key_env, local.get(key_env))
    if not secret or not secret.strip():
        raise ValueError(f"Missing model credential {key_env}")
    return dict(
        api_key=secret.strip(),
        base_url=url,
        timeout=cfg.OPENAI_TIMEOUT,
        max_retries=cfg.OPENAI_MAX_RETRIES,
    )


def provider_options() -> tuple[dict[str, dict], int]:
    """Resolve trusted provider endpoints once at model worker startup."""
    from dotenv import dotenv_values

    local = dotenv_values(os.getenv("MODEL_ENV_FILE", CONFIG.with_name(".env")), interpolate=False)
    cfg = Model.model_validate(
        {k: os.environ.get(k, local.get(k, v)) for k, v in defaults().model.model_dump().items()}
    )
    profiles = {
        p.name: _endpoint_options(cfg, local, p.base_url, p.api_key_env)
        for p in cfg.MODEL_PROVIDERS
    }
    if cfg.ENABLE_DEFAULT_PROVIDER:
        profiles[""] = _endpoint_options(cfg, local, cfg.OPENAI_BASE_URL, cfg.OPENAI_API_KEY_ENV)
    return profiles, cfg.OPENAI_MAX_COMPLETION_TOKENS


def model_options():
    """Return the default provider for single-provider callers."""
    profiles, ceiling = provider_options()
    if "" not in profiles:
        raise ValueError("Default provider is disabled")
    return profiles[""], ceiling


if __name__ == "__main__":
    get_settings()
    print("Configuration valid. Model credentials are checked by the model process.")
