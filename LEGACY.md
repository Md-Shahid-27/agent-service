# Disposable MCP agent worker

Run on a dedicated, disposable Linux VM outside production. Deny routes to production, private services and cloud metadata. Give the VM no cloud role, production secrets, shared storage or production Docker context. Allow runtime egress only to the approved model endpoint through a controlled gateway. Use a dedicated low-budget API key. The controller can access its own VM and Docker daemon. The model only receives three file tools.

## Setup

Use Python 3.12 with venv and a local rootless Docker daemon with systemd and cgroup v2. Confirm CPU, memory and PID controllers are delegated and Docker reports no limit warnings. Keep default seccomp enabled.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
# In the separate mcp-service repository, run docker build -t scratch-mcp:local .
.venv/bin/python -m unittest -v
.venv/bin/python agent.py --smoke
```

The smoke test starts two containers and checks file operations, absolute path denial and that the second task cannot see the first task's probe. It needs no model key. Run with normal Python assertions enabled.

Inject OPENAI_API_KEY and OPENAI_MODEL into the controller environment using your secret manager. Choose a chat completions model supporting function tools.

```sh
echo 'Write a short checklist to plan.txt, read it back and return the checklist.' | .venv/bin/python agent.py
```

One trusted job per process. Stdout returns a JSON string. No public listener. Limit concurrent jobs at the queue. Never execute output or render it as trusted HTML. Prompts and file contents may reach the model provider. Use synthetic data only.

## Boundaries

The MCP process uses stdio, a read-only image and volatile /work. It gets no host bind mounts, Docker socket or model credentials. The file API accepts flat names only. No shell, arbitrary MCP registration or external actions. Nine model calls maximum with a 90-second cooperative session timeout. Enforce an independent VM lifetime and cost limits outside the process, since crashes can prevent cleanup.

Development starter. Before deployment lock dependencies with hashes, pin and scan image digests, test runtime limits and network policy on the worker, and add authenticated job admission, rate limits and redacted auditing. Containers share a kernel. Use a fresh isolated VM per untrusted tenant or job, especially before adding code execution.

## Optional Firecracker execution mode (prototype)

The Docker instructions above apply only to file mode. The Docker image is not a Firecracker image. No VM provisioner is included. Use a dedicated KVM worker with a trusted supervisor and Firecracker jailer. For each job:

1. Boot a fresh, verified Linux kernel with virtio-vsock and a read-only guest rootfs containing /bin/sh, /usr/bin/python3, guest.py and an empty /etc/agent-guest marker. Disable network devices, metadata, host shares and guest-initiated host services. Exclude credentials. Mount /work as a bounded tmpfs owned by UID 10001. Start guest.py as that unprivileged UID with no capabilities, no new privileges and process limits.
2. Configure a unique vsock UDS in a private per-job directory. Give the controller access only to this socket, never the VM management socket. Set FIRECRACKER_VSOCK to its absolute host path in the controller environment. Run agent.py with the job on stdin. This selects run_shell and run_python instead of Docker tools. Never accept socket paths from user input.
3. Enforce VM CPU, RAM, I/O and wall-clock budgets externally. Destroy the VM and discard all state on completion, error or deadline. Commands share the whole guest and may leave background processes or tamper with guest results. The 8-second process timeout is best effort. Treat all output as untrusted.
4. Before use, verify execution, isolation, teardown and resource exhaustion behavior on a disposable worker. The local tests use a simulated vsock peer only.

## Production MCP design (not connected)

Use a separate authenticated read gateway. Run it in the production network with narrowly scoped read credentials. Authorize each request against caller identity and tenant outside the model. Start with a fixed get_service_health(service_id) operation returning only a status enum. Reject unknown fields, unauthorized services and unapproved operations. No raw SQL, URLs, shell or arbitrary paths. Apply rate and result limits, redact before model access, and audit caller, operation, scope and decision. Do not trust tool annotations alone.

Keep the production reader and execution agent in separate contexts with separate tool sets. If analysis requires production data, pass only approved fields through a deterministic export step. Never let guest output trigger new production requests. Do not send sensitive results to an external model without explicit data policy approval.
