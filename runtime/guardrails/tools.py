"""Validation for the legacy guest client."""

from settings import get_settings

SANDBOX_TOOLS = ("run_shell", "run_python")


def validate_code(name: str, args: dict) -> str:
    """Check the guest operation and UTF-8 payload size before opening VSOCK."""
    if name not in SANDBOX_TOOLS or not isinstance(args, dict) or set(args) != {"code"}:
        raise ValueError("Invalid execution request")
    code = args["code"]
    if (
        not isinstance(code, str)
        or len(code.encode("utf-8")) > get_settings().sandbox.COMMAND_MAX_BYTES
    ):
        raise ValueError("Invalid code")
    return code
