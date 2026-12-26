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

The [phase.Agent/Run RPC](agent.proto) accepts a Struct containing task and either system or agent_id. It returns answer, agent_id, version and job_id. An agent ID selects the latest published revision. A system selects its pinned version. The model process fetches that exact published version for every completion and rejects mismatched agent IDs or versions. No run accepts model or prompt overrides. If the registry is unavailable, the job fails.

## Deployment settings

[config.example.yaml](config.example.yaml) contains the shared defaults. Copy it to `config.yaml` for local overrides, or set `AGENT_CONFIG` to another YAML path. The model worker reads the key named by `OPENAI_API_KEY_ENV` from its environment or the adjacent `.env` file. For Groq, set `OPENAI_BASE_URL` to `https://api.groq.com/openai/v1` and `OPENAI_API_KEY_ENV` to `GROQ_API_KEY`. Keep `config.yaml` and `.env` private.

The registry supplies model selection, prompt, sampling, agent budgets and tool grants. Local credentials, allowed endpoints and service safety ceilings remain deployment controls. This prototype assumes one trusted user with private sockets.

Remove REQUIRE_REGISTRY, OPENAI_MODEL, OPENAI_ALLOWED_MODELS, AGENT_SYSTEM_PROMPT and LEGACY_SYSTEM_PROMPT from any old override YAML. Configure allowed model IDs in AGENT_MODELS on the registry. Old revisions missing the new required settings must be updated and published again. The generated [registry contract](registry_api/registry.proto) is vendored from the registry repo.

### Named providers

The model worker loads trusted OpenAI-compatible endpoints at startup. An empty registry `provider` uses the existing default. To operate exclusively with a named profile, put this in the worker's `AGENT_CONFIG` file and supply `PRIVATE_MODEL_KEY` in its environment or `MODEL_ENV_FILE`.

```yaml
model:
  ENABLE_DEFAULT_PROVIDER: false
  MODEL_PROVIDERS:
    - name: private
      base_url: https://models.example.com/v1
      api_key_env: PRIVATE_MODEL_KEY
```

Select `"provider": "private"` on a registry revision together with the model ID. Unknown or disabled profiles fail closed. Registry changes can switch among loaded profiles without a worker restart. Deployments can override `MODEL_PROVIDERS` with a JSON array. All profiles use the worker's timeout, retry and completion-token ceilings. Keep the profile list and credential references under deployment control.

### Per-job policies and logging

- The published configuration's optional `max_tool_calls` counts dispatch attempts, including tool failures. Zero skips MCP connections entirely. Omit the field to use the existing step limit. When the call limit is reached the next allowed model turn receives no tools. The independent `max_steps` and timeout limits still apply.
- `disable_sandbox: true` skips any MCP server with sandbox capabilities, including unclassified endpoints. See [MCP permissions](MCP.md).
- Each Agent.Run request gets a random `x-job-id` propagated to internal model and registry RPCs. The agent returns it in response metadata. Structured JSON session logs include agent ID, revision and job ID. The finish event includes outcome, duration in milliseconds and dispatched tool count as `steps`. The job ID is for correlation only.

## Code map

| Responsibility | Location |
|---|---|
| Agent RPC, CLI and session | [runtime/agent](runtime/agent/) |
| Server selection and tool routing | [MCP clients](runtime/agent/mcp.py) |
| Planning and execution | [workflow](runtime/orchestration/workflow.py) |
| Task and model-call validation | [guardrails](runtime/guardrails/) |
| Provider credentials and requests | [model](runtime/model/) |
| Legacy CLI and Docker smoke check | [LEGACY.md](LEGACY.md) |
