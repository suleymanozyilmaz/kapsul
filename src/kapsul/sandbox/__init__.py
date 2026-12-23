"""Sandbox backends.

Every backend gives the agent the same guarantees (see docs/security.md):
  - network: only the Evren gateway, through the filtering CONNECT proxy (kapsul/proxy.py);
  - writes: only the working tree, a per-run temp dir and the git objects/ref of the agent's own branch;
    git hooks and config are never writable;
  - secrets: `.env`, `.env.*` (except `.env.example`) and `secrets/` cannot be read; the operator's home
    credentials (~/.ssh, ~/.aws, ~/.claude, kapsul's own credentials ...) are not visible;
  - a fresh Claude Code config dir per run, deleted afterwards.
"""
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from kapsul.gitinfo import Layout


@dataclass
class RunSpec:
    job: str
    layout: Layout
    command: list            # claude argv
    env: dict                # non-secret environment
    secret_env: dict         # e.g. {"ANTHROPIC_AUTH_TOKEN": "..."}: never put on a command line
    endpoint: str            # host:port the proxy may reach
    task: bytes              # prompt, fed on stdin
    ca_file: Path | None = None
    image: str = ""
    memory: str = ""
    cpus: str = ""
    extra: dict = field(default_factory=dict)


@dataclass
class Result:
    returncode: int
    stdout: str
    stderr: str


class BackendUnavailable(Exception):
    pass


def engine_running(engine: str) -> tuple[bool, str]:
    exe = shutil.which(engine)
    if not exe:
        return False, f"{engine} is not installed"
    try:
        fmt = "{{.ServerVersion}} {{.OSType}}" if engine == "docker" else "{{.Version.Version}} {{.Host.OS}}"
        r = subprocess.run([exe, "info", "--format", fmt], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"{engine} did not answer: {e}"
    version, _, os_type = r.stdout.strip().partition(" ")
    # `docker info --format` can exit 0 with a blank version when the daemon is down.
    if r.returncode != 0 or not version:
        msg = (r.stderr or r.stdout).strip().splitlines()
        detail = msg[-1][:160] if msg else "no output"
        hint = " - start Docker Desktop" if engine == "docker" and sys.platform in ("win32", "darwin") else ""
        return False, f"{engine} is installed but not running{hint} ({detail})"
    if os_type and os_type != "linux":
        return False, (f"{engine} runs {os_type} containers; kapsul needs Linux containers "
                       "(Docker Desktop: \"Switch to Linux containers\")")
    return True, version


def macos_available() -> tuple[bool, str]:
    if sys.platform != "darwin":
        return False, "sandbox-exec is macOS only"
    if not Path("/usr/bin/sandbox-exec").exists():
        return False, "/usr/bin/sandbox-exec not found"
    return True, "sandbox-exec"


def choose(name: str):
    """Returns a backend instance for a configured name ('auto' picks the first available)."""
    from kapsul.sandbox import container, macos, unsafe
    if name == "none":
        return unsafe.NoSandbox()
    if name in ("docker", "podman"):
        ok, why = engine_running(name)
        if not ok:
            raise BackendUnavailable(why)
        return container.ContainerBackend(name)
    if name == "macos":
        ok, why = macos_available()
        if not ok:
            raise BackendUnavailable(why)
        return macos.MacOSBackend()
    reasons = []
    for engine in ("docker", "podman"):
        ok, why = engine_running(engine)
        if ok:
            return container.ContainerBackend(engine)
        reasons.append(why)
    ok, why = macos_available()
    if ok:
        return macos.MacOSBackend()
    reasons.append(why)
    raise BackendUnavailable("no sandbox available: " + "; ".join(reasons) +
                             ". Install Docker Desktop or Podman (or run on macOS). See `kapsul doctor`.")
