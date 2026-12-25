# Agent service

A LangGraph agent with a separate model process and configurable MCP clients. The agent communicates with tools exclusively through MCP in the main workflow. The Go agent registry lives in agent-registry. The workspace MCP server, tool catalog, SQL fixtures, Claude Code and Codex examples, and sandbox worker live in the independent mcp-service repository.

## Setup

Run from this directory with Python 3.12. The tests include a temporary stdio MCP server and do not need a model key or a workspace MCP checkout.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python settings.py
.venv/bin/python -m unittest -v
```

## Run a published agent

1. Start the [agent registry](https://github.com/Md-Shahid-27/agent-registry) and follow its create and publish examples. Select a model supported by your provider. Optionally pin a system to that version.
2. Set AGENT_REGISTRY_SOCKET to the registry's absolute socket path for **both** the model and agent processes. With sibling checkouts, use `export AGENT_REGISTRY_SOCKET="$(cd ../agent-registry && pwd)/run/agent-registry.sock"` in each terminal.
3. Start `.venv/bin/python model.py` with OPENAI_API_KEY. For local development, copy .env.example to .env and keep it private.
4. Configure trusted [MCP connections](MCP.md) for any tools the agent uses. Start `.venv/bin/python -m runtime --serve` in another terminal with those credentials.
5. Submit a job with exactly one selector.

```sh
echo 'Check checkout health' | .venv/bin/python -m runtime --system billing
echo 'Check checkout health' | .venv/bin/python -m runtime --agent-id ops
```

The [phase.Agent/Run RPC](agent.proto) accepts a Struct containing task and either system or agent_id. It returns answer, agent_id and version. An agent ID selects the latest published revision. A system selects its pinned version. The model process fetches that exact published version for every completion and rejects mismatched agent IDs or versions. No run accepts model or prompt overrides. If the registry is unavailable, the job fails.

## Deployment settings

[config.yaml](config.yaml) holds transport settings and hard ceilings. The registry supplies model selection, prompt, sampling, agent budgets and tool grants. Local credentials, allowed endpoints and service safety ceilings remain deployment controls. This prototype assumes one trusted user with private sockets.

Remove REQUIRE_REGISTRY, OPENAI_MODEL, OPENAI_ALLOWED_MODELS, AGENT_SYSTEM_PROMPT and LEGACY_SYSTEM_PROMPT from any old override YAML. Configure allowed model IDs in AGENT_MODELS on the registry. Old revisions missing the new required settings must be updated and published again. The generated [registry contract](registry_api/registry.proto) is vendored from the registry repo.

## Code map

| Responsibility | Location |
|---|---|
| Agent RPC, CLI and session | [runtime/agent](runtime/agent/) |
| Server selection and tool routing | [MCP clients](runtime/agent/mcp.py) |
| Planning and execution | [workflow](runtime/orchestration/workflow.py) |
| Task and model-call validation | [guardrails](runtime/guardrails/) |
| Provider credentials and requests | [model](runtime/model/) |
| Legacy CLI and Docker smoke check | [LEGACY.md](LEGACY.md) |
