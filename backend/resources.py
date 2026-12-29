"""Per-process policy for local media work. Hosted dispatch never acquires a media slot."""

from __future__ import annotations
import os
import psutil
import subprocess
import threading
from contextlib import contextmanager
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

CPUS = os.cpu_count() or 2


class Mode(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    mode: Literal["responsive", "balanced", "throughput", "custom"] = "balanced"
    encode: int = Field(6, ge=1, le=16)
    inference: int = Field(4, ge=1, le=12)
    parallel: int = Field(1, ge=1, le=3)

    def effective(self):
        n, ai, parallel = {
            "responsive": (2, 2, 1),
            "balanced": (6, 4, 1),
            "throughput": (10, 8, 2),
            "custom": (self.encode, self.inference, self.parallel),
        }[self.mode]
        return min(n, CPUS), min(ai, CPUS), min(parallel, CPUS)


_policy = Mode()
_cond = threading.Condition()
_count = 0


def configure(policy):
    global _policy
    with _cond:
        _policy = policy
        _cond.notify_all()


def current():
    return _policy


def admission(policy: Mode) -> Mode:
    """Reduce new admissions on a constrained host. Never interrupt in-flight processes."""
    encode, inference, parallel = policy.effective()
    try:
        memory = psutil.virtual_memory()
        if memory.available < min(2 * 1024**3, memory.total * 0.12):
            return Mode(mode="custom", encode=min(2, encode), inference=inference, parallel=1)
        if policy.mode == "balanced" and psutil.cpu_percent() >= 90:
            return Mode(mode="custom", encode=min(3, encode), inference=inference, parallel=1)
    except (OSError, psutil.Error):
        pass
    return policy


@contextmanager
def capacity():
    global _count
    with _cond:
        while True:
            policy = admission(_policy)
            if _count < policy.effective()[2]:
                break
            _cond.wait(timeout=1)
        _count += 1
    try:
        yield policy
    finally:
        with _cond:
            _count -= 1
            _cond.notify_all()


def flags(policy):
    return getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) if policy.mode != "throughput" else 0


def bounded(args, policy):
    """Explicit narrower limits survive. Each -i starts a new FFmpeg option scope."""
    n = policy.effective()[0]
    result = []
    for option in ("-filter_threads", "-filter_complex_threads"):
        if option not in args:
            result.extend([option, str(min(3, n))])
    have_threads = False
    for i, arg in enumerate(args):
        if arg == "-threads":
            have_threads = True
        if arg == "-i":
            if not have_threads:
                result.extend(["-threads", str(min(n, 2))])
            have_threads = False
        if i and args[i - 1] in ("-threads", "-filter_threads", "-filter_complex_threads"):
            arg = str(min(n, int(arg)) or n)
        result.append(str(arg))
    if not have_threads and "libx264" in args:
        result[-1:-1] = ["-threads", str(n)]
    return result
