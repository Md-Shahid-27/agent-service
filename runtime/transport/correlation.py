"""Per-request correlation metadata for internal RPCs only."""

import re
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import uuid4

_current = ContextVar("job_id", default="")


def current_job_id() -> str:
    return _current.get()


def job_metadata() -> tuple[tuple[str, str], ...]:
    value = current_job_id()
    return (("x-job-id", value),) if value else ()


@contextmanager
def job_scope(metadata=()):
    """Create a new ID or accept a single validated internal ID."""
    ids = [value for key, value in metadata if key == "x-job-id"]
    job_id = ids[0] if len(ids) == 1 and re.fullmatch("[a-f0-9]{32}", ids[0]) else uuid4().hex
    token = _current.set(job_id)
    try:
        yield job_id
    finally:
        _current.reset(token)
