"""One rootless Docker container and MCP stdio session per file task."""

import asyncio
import json
import os
import secrets
import subprocess
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from settings import Legacy, get_settings


def _check_daemon(timeout: int) -> None:
    raw = subprocess.check_output(["docker", "info", "--format", "{{json .}}"], timeout=timeout)
    info = json.loads(raw)
    if (
        "name=rootless" not in info["SecurityOptions"]
        or info["CgroupVersion"] != "2"
        or info["CgroupDriver"] != "systemd"
    ):
        raise RuntimeError("Require rootless Docker with cgroup v2 and systemd")


def _container(name: str, docker: Legacy) -> StdioServerParameters:
    workspace = (
        "--tmpfs=/work:rw,noexec,nosuid,nodev,"
        f"size={docker.DOCKER_WORK_MIB}m,uid=10001,gid=10001,mode=0700"
    )
    args = [
        "run",
        "--rm",
        "-i",
        "--pull=never",
        "--name",
        name,
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=10001:10001",
        f"--pids-limit={docker.DOCKER_PIDS}",
        f"--memory={docker.DOCKER_MEMORY_MIB}m",
        f"--memory-swap={docker.DOCKER_MEMORY_MIB}m",
        f"--cpus={docker.DOCKER_CPUS}",
        "--log-driver=none",
        workspace,
        docker.DOCKER_IMAGE,
    ]
    keys = ("DOCKER_HOST", "DOCKER_CONTEXT", "XDG_RUNTIME_DIR")
    env = {key: os.environ[key] for key in keys if key in os.environ}
    return StdioServerParameters(command="docker", args=args, env=env)


@asynccontextmanager
async def file_session() -> AsyncIterator[ClientSession]:
    cfg = get_settings()
    timeout = cfg.legacy.DOCKER_TIMEOUT
    _check_daemon(timeout)
    name = "scratch-" + secrets.token_hex(16)
    params = _container(name, cfg.legacy)
    try:
        async with (
            asyncio.timeout(cfg.agent.AGENT_TIMEOUT),
            stdio_client(params) as streams,
            ClientSession(*streams) as session,
        ):
            await session.initialize()
            yield session
    finally:
        # Also clean up when MCP initialization fails or a task is cancelled.
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=timeout)


async def smoke_test(session: ClientSession) -> str:
    """Check a fresh workspace, basic I/O and the absolute path restriction."""
    listing = await session.call_tool("list_files", {})
    if listing.isError or "probe.txt" in str(listing):
        raise RuntimeError("Expected a fresh workspace")
    written = await session.call_tool("write_file", {"name": "probe.txt", "content": "ok"})
    if written.isError:
        raise RuntimeError("Workspace write failed")
    read = await session.call_tool("read_file", {"name": "probe.txt"})
    if read.isError or not read.content or getattr(read.content[0], "text", None) != "ok":
        raise RuntimeError("Workspace read failed")
    denied = await session.call_tool("read_file", {"name": "/etc/passwd"})
    if not denied.isError:
        raise RuntimeError("Absolute path was accepted")
    return "Smoke test passed"
