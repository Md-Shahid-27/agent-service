# Compatibility commands

`python agent.py --agent-id ops` and `python phase1.py --system billing` use the same registry-backed gRPC client as `python -m runtime`. Task-only execution and the direct model/guest loop have been retired. See [setup](README.md).

`python agent.py --smoke` still tests two independent Docker scratch sessions without invoking a model. Build scratch-mcp:local using the mcp-service root Dockerfile on a dedicated rootless Docker worker with cgroup v2 and systemd. Run the smoke command from this checkout.
