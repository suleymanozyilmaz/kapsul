"""Local usage log, daily quota and concurrency slots.

The gateway's own counter is authoritative; this log is an approximation that lets kapsul refuse to start a job
once a local threshold is reached and show what each job cost.

Counted against the quota: input + output tokens. Cache reads are logged separately and not counted (the gateway
does not count them either). The quota day runs from `quota_reset` to `quota_reset` the next day.
"""
import datetime
import json
import os
import sys
import time
from pathlib import Path

from kapsul import paths


def quota_day(reset="00:00", now=None) -> str:
    now = now or datetime.datetime.now()
    hh, mm = (int(x) for x in reset.split(":"))
    return (now - datetime.timedelta(hours=hh, minutes=mm)).date().isoformat()


def records(log: Path | None = None):
    log = log or paths.usage_log()
    if not log.exists():
        return
    with log.open(encoding="utf-8") as f:
        for line in f:
            try:
                yield json.loads(line)
            except ValueError:
                continue


def used_on(day: str, log: Path | None = None) -> int:
    return sum(int(r.get("input_tokens") or 0) + int(r.get("output_tokens") or 0)
               for r in records(log) if r.get("day") == day)


def jobs_on(day: str, log: Path | None = None):
    return [r for r in records(log) if r.get("day") == day]


def over_threshold(used: int, quota: int, threshold: float) -> bool:
    """True if a new job must not start. quota or threshold 0 means no local cutoff."""
    return bool(quota and threshold and used >= quota * threshold)


def usage_from_result(result: dict) -> dict:
    u = result.get("usage") or {}
    return {
        "input_tokens": int(u.get("input_tokens") or 0),
        "output_tokens": int(u.get("output_tokens") or 0),
        "cache_read_tokens": int(u.get("cache_read_input_tokens") or 0),
        "cache_write_tokens": int(u.get("cache_creation_input_tokens") or 0),
    }


def record(entry: dict, log: Path | None = None):
    log = log or paths.usage_log()
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# --- concurrency slots -------------------------------------------------------------------------------------------

def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        # os.kill(pid, 0) would terminate the process on Windows; ask the kernel instead.
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259   # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class Slot:
    """One of `limit` concurrent-job slots, held as a lock file <state>/slots/<n>.lock containing the pid.

    Stale slots (dead pid) are reclaimed. limit 0 means unlimited."""

    def __init__(self, limit: int, job: str, directory: Path | None = None):
        self.limit, self.job = limit, job
        self.dir = directory or paths.state_dir() / "slots"
        self.path = None

    def try_acquire(self) -> bool:
        if not self.limit:
            return True
        self.dir.mkdir(parents=True, exist_ok=True)
        for n in range(self.limit):
            p = self.dir / f"{n}.lock"
            for _ in range(2):
                try:
                    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                except FileExistsError:
                    try:
                        held = json.loads(p.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        held = {}
                    if pid_alive(int(held.get("pid") or 0)):
                        break
                    try:
                        p.unlink()   # stale: owner died without releasing
                    except FileNotFoundError:
                        pass
                    continue
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump({"pid": os.getpid(), "job": self.job, "since": int(time.time())}, f)
                self.path = p
                return True
        return False

    def holders(self):
        out = []
        for p in sorted(self.dir.glob("*.lock")) if self.dir.exists() else []:
            try:
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
        return out

    def release(self):
        if self.path:
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass
            self.path = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()
