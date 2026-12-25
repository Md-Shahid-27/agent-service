# Agent service

A LangGraph agent with a separate model process and configurable MCP clients. The agent communicates with tools exclusively through MCP in the main workflow. The workspace MCP server, registry, SQL fixtures, Claude Code and Codex examples, and sandbox worker live in the independent mcp-service repository.

## Setup

Run from this directory with Python 3.12. The tests include a temporary stdio MCP server and do not need a model key or a workspace MCP checkout.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python settings.py
.venv/bin/python -m unittest -v
```

1. Configure [MCP clients](MCP.md) in [mcp_servers.yaml](mcp_servers.yaml). For the default workspace, start the separate MCP service and supply its MCP_TOKEN to the agent process. For other tools, replace the workspace entry.
2. Start `.venv/bin/python model.py` with OPENAI_MODEL and OPENAI_API_KEY.
3. Start `.venv/bin/python -m runtime --serve` with the required MCP credentials in another terminal.
4. Submit a task from a third terminal.

```sh
echo 'Get checkout health.' | .venv/bin/python -m runtime
```

The original `python phase1.py --serve` and `python phase1.py` commands remain available. Model and agent communicate via [local gRPC](agent.proto). Keep the socket directory private. This prototype assumes a single trusted user.

## Code map

| Responsibility | Location |
|---|---|
| Agent RPC, CLI and session | [runtime/agent](runtime/agent/) |
| Server selection and tool routing | [MCP clients](runtime/agent/mcp.py) |
| Planning and execution | [workflow](runtime/orchestration/workflow.py) |
| Task and model-call validation | [guardrails](runtime/guardrails/) |
| Provider credentials and requests | [model](runtime/model/) |
| Legacy standalone demo | [LEGACY.md](LEGACY.md) |

## Configuration

Edit [config.yaml](config.yaml) for shared defaults. Set AGENT_CONFIG to a YAML override. Uppercase environment variables override individual values. The agent reads the MCP server list on every job. Restart affected processes after changing the main YAML. The sandbox and legacy sections here apply only to the older standalone demo. Configure the workspace VM and tool policies inside the independent MCP service.

For local model setup, copy the example once and edit the private file.

```sh
umask 077
cp -n .env.example .env
chmod 600 .env
```

Fill in OPENAI_MODEL and OPENAI_API_KEY. Only model.py and the standalone legacy agent.py read model settings from .env. The default location is beside the selected YAML file. MODEL_ENV_FILE can point to a separate private file. Model settings take precedence in this order.

1. Process environment
2. Model .env file
3. AGENT_CONFIG overrides
4. Bundled config.yaml

Keep secrets out of YAML. OPENAI_API_KEY_ENV names the variable containing the credential. Use a dedicated credential for each trusted endpoint because the configured base URL receives prompts and authorization headers. Only loopback URLs can use plain HTTP. The endpoint must support OpenAI Chat Completions with tools and max_completion_tokens. The overall job timeout caps API retries and VM boot time. Service sockets, databases and VM settings use YAML or process environment only.


## Registry-backed runs

Agent Services by Shahid and Suresh

The [agent registry](https://github.com/Md-Shahid-27/agent-registry) owns CreateAgent, DraftAgent, PublishAgent and system bindings. After creating the sample ops agent and billing selection, set AGENT_REGISTRY_SOCKET in the **agent server** environment to the absolute socket created by that repository. The default is run/agent-registry.sock relative to this working directory.

```sh
export AGENT_REGISTRY_SOCKET="$(cd ../agent-registry && pwd)/run/agent-registry.sock"
export REQUIRE_REGISTRY=true
.venv/bin/python -m runtime --serve
```

In another terminal, choose one selector.

```sh
echo 'Check checkout health' | .venv/bin/python -m runtime --system billing
echo 'Check checkout health' | .venv/bin/python -m runtime --agent-id ops
```

The [phase.Agent/Run API](agent.proto) accepts protobuf Struct requests such as `{"task":"Check checkout","system":"billing"}` or `{"task":"Check checkout","agent_id":"ops"}`. The RPC returns answer, agent_id and version for a selected profile. The CLI prints the answer. Resolution occurs once per run. New drafts do not change active jobs. The registry API contract is vendored in [registry_api](registry_api/registry.proto).

The default REQUIRE_REGISTRY=false preserves task-only requests with local YAML policy. Set it to true when callers must select a published configuration. Invalid or unresolved selectors never fall back to the local policy. This single-user prototype does not authorize different callers for different systems.

The deployment prompt is retained alongside the selected prompt. The local budget caps apply even when a profile requests higher limits. Only the configured default model and any names explicitly listed in OPENAI_ALLOWED_MODELS (comma-separated in config.yaml or the model process environment) are available. Access is checked against [mcp_servers.yaml](mcp_servers.yaml). Empty access skips all MCP connections. Model keys stay in the model process.
