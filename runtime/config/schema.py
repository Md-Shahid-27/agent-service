"""Types and constraints for each section of config.yaml."""

from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

Text = Annotated[str, Field(min_length=1)]
Seconds = Annotated[int, Field(ge=1, le=3600)]


class Section(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        hide_input_in_errors=True,
        allow_inf_nan=False,
    )


class Model(Section):
    OPENAI_ALLOWED_MODELS: str = ""
    OPENAI_MODEL: str
    OPENAI_BASE_URL: Text
    OPENAI_API_KEY_ENV: str = Field(pattern=r"^[a-zA-Z_][a-zA-Z0-9_]*$")
    OPENAI_TIMEOUT: Seconds
    OPENAI_MAX_RETRIES: int = Field(ge=0, le=5)
    OPENAI_MAX_COMPLETION_TOKENS: int = Field(ge=1, le=1000000)


class Agent(Section):
    REQUIRE_REGISTRY: bool = False
    AGENT_MAX_STEPS: int = Field(ge=1, le=100)
    AGENT_TIMEOUT: Seconds
    AGENT_MAX_TASK_CHARS: int = Field(ge=1, le=1000000)
    AGENT_TOOL_OUTPUT_CHARS: int = Field(ge=1, le=65536)
    AGENT_SYSTEM_PROMPT: Text


class Services(Section):
    AGENT_REGISTRY_SOCKET: Text = "run/agent-registry.sock"
    AGENT_SOCKET: Text
    MODEL_SOCKET: Text


class Sandbox(Section):
    FIRECRACKER_VSOCK: str
    COMMAND_TIMEOUT: int = Field(ge=1, le=60)
    COMMAND_MAX_BYTES: int = Field(ge=1, le=16384)
    COMMAND_OUTPUT_BYTES: int = Field(ge=1, le=8192)


class Rpc(Section):
    RPC_CONCURRENCY: int = Field(ge=1, le=1024)
    RPC_MAX_BYTES: int = Field(ge=1024, le=16777216)
    RPC_GRACE_SECONDS: Seconds


class Legacy(Section):
    DOCKER_IMAGE: str = Field(pattern=r"^[a-z0-9][a-zA-Z0-9._/:@-]*$")
    DOCKER_MEMORY_MIB: PositiveInt
    DOCKER_PIDS: PositiveInt
    DOCKER_CPUS: float = Field(gt=0)
    DOCKER_WORK_MIB: PositiveInt
    DOCKER_TIMEOUT: Seconds
    LEGACY_SYSTEM_PROMPT: Text


class Mcp(Section):
    MCP_SERVERS_FILE: Text


class Settings(Section):
    mcp: Mcp
    model: Model
    agent: Agent
    services: Services
    sandbox: Sandbox
    rpc: Rpc
    legacy: Legacy

    @property
    def session_deadline(self) -> int:
        """Allow the server time to clean up after the agent timeout."""
        return self.agent.AGENT_TIMEOUT + self.rpc.RPC_GRACE_SECONDS

    @model_validator(mode="after")
    def validate_limits(self):
        sockets = [
            Path(v).resolve()
            for k, v in self.services.model_dump().items()
            if k.endswith("_SOCKET")
        ]
        if len(set(sockets)) != len(sockets):
            raise ValueError("Each service needs a distinct socket")
        return self
