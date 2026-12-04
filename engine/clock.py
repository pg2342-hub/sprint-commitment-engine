"""Simulated clock. During a replay, now() returns the replay's time, so every
rule and every logged action sees only what was known at that moment."""
from contextlib import contextmanager
from datetime import datetime, timezone

_sim = None


def now():
    return _sim if _sim is not None else datetime.now(timezone.utc)


def set_time(t):
    global _sim
    _sim = t


@contextmanager
def replaying():
    global _sim
    prev = _sim
    try:
        yield set_time
    finally:
        _sim = prev


def ts(s):
    """Parse an ISO time or a YYYY-MM-DD date (taken as 00:00 UTC)."""
    if len(s) == 10:
        return datetime.fromisoformat(s + "T00:00:00+00:00")
    return datetime.fromisoformat(s.replace("Z", "+00:00"))
