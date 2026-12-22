"""macOS backend: Apple's sandbox-exec with kapsul/data/macos.sb, no container engine needed.

The proxy runs on the host (outside the sandbox) on 127.0.0.1; the sandbox may only talk to loopback. The agent
starts in a new session (setsid) so that the profile's "(target others)" rules cover every process outside it,
and the whole process group is stopped on exit or on a signal.
"""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from kapsul import paths
from kapsul.sandbox import Result, RunSpec, process

PROFILE = Path(__file__).resolve().parent.parent / "data" / "macos.sb"
PROXY = Path(__file__).resolve().parent.parent / "proxy.py"
BASE_PATH = ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin", "/usr/local/go/bin"]


def real(p) -> str:
    return os.path.realpath(p)


def parameters(spec: RunSpec, tmp: Path, cache: Path) -> dict:
    lay, home = spec.layout, real(Path.home())
    wt = real(lay.worktree)
    common, gitdir = real(lay.common), real(lay.gitdir)
    params = {
        "HOME": home, "WT": wt, "WT_ROOT": os.path.dirname(wt), "MAIN_REPO": real(lay.main_repo),
        "COMMON_GIT": common, "GITDIR": gitdir,
        "BRANCH_REF": os.path.join(common, "refs", "heads", lay.branch),
        "BRANCH_LOG": os.path.join(common, "logs", "refs", "heads", lay.branch),
        "TMP": real(tmp), "GOCACHE": real(cache / "go-build"), "NPMCACHE": real(cache / "npm"),
        "CA_FILE": real(spec.ca_file) if spec.ca_file else "/nonexistent/kapsul-no-ca",
        "KAPSUL_CONFIG": real(paths.config_dir()), "KAPSUL_STATE": real(paths.state_dir()),
    }
    parents, cur = [], os.path.dirname(wt)
    while cur.startswith(home + os.sep) and len(parents) < 6:
        parents.append(cur)
        cur = os.path.dirname(cur)
    for i, p in enumerate((parents + ["/"] * 6)[:6], 1):
        params[f"PARENT{i}"] = p
    return params


def sandbox_path(extra=()):
    """Fixed PATH (the caller's PATH is not inherited) plus the directories of claude and node, wherever they are
    installed (~/.local/bin, nvm, Homebrew)."""
    out = list(BASE_PATH) + [str(Path.home() / ".local" / "bin")]
    for tool in ("claude", "node", "go"):
        found = shutil.which(tool)
        if found:
            out.append(str(Path(real(found)).parent))
            out.append(str(Path(found).parent))
    return ":".join(dict.fromkeys(list(extra) + out))


class MacOSBackend:
    name = "macos"

    def start_proxy(self, endpoint, tmp: Path):
        proc = subprocess.Popen([sys.executable, "-I", str(PROXY), endpoint], stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True)
        line = proc.stdout.readline()
        if not line.startswith("PORT "):
            proc.kill()
            raise RuntimeError("network proxy did not start")
        return proc, int(line.split()[1])

    def run(self, spec: RunSpec, log=print) -> Result:
        if not PROFILE.exists():
            raise RuntimeError(f"sandbox profile missing: {PROFILE}")
        cache = paths.cache_dir()
        for d in ("go-build", "npm"):
            (cache / d).mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix="kapsul-sandbox-"))
        (tmp / "claude").mkdir()
        proxy = None
        try:
            env = {
                "HOME": real(Path.home()), "PATH": sandbox_path(), "LANG": os.environ.get("LANG", "en_US.UTF-8"),
                "TERM": os.environ.get("TERM", "dumb"), "TMPDIR": real(tmp), "CLAUDE_CODE_TMPDIR": real(tmp),
                "CLAUDE_CONFIG_DIR": real(tmp / "claude"), "GOCACHE": real(cache / "go-build"),
                "npm_config_cache": real(cache / "npm"),
                "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "gc.auto", "GIT_CONFIG_VALUE_0": "0",
            }
            host = spec.endpoint.rsplit(":", 1)[0]
            if host not in ("localhost", "127.0.0.1"):
                proxy, port = self.start_proxy(spec.endpoint, tmp)
                url = f"http://127.0.0.1:{port}"
                env.update({"HTTPS_PROXY": url, "https_proxy": url, "HTTP_PROXY": url, "http_proxy": url,
                            "NO_PROXY": "localhost,127.0.0.1", "no_proxy": "localhost,127.0.0.1"})
            if spec.ca_file:
                env["NODE_EXTRA_CA_CERTS"] = real(spec.ca_file)
            env.update(spec.env)
            # The environment is built from scratch (nothing is inherited from the caller) and handed over by
            # exec, so the token never appears on a command line.
            env.update(spec.secret_env)
            argv = ["/usr/bin/sandbox-exec", "-f", str(PROFILE)]
            for k, v in parameters(spec, tmp, cache).items():
                argv += ["-D", f"{k}={v}"]
            argv += list(spec.command)
            return self._run_grouped(argv, spec, env)
        finally:
            if proxy:
                proxy.terminate()
                try:
                    proxy.wait(5)
                except subprocess.TimeoutExpired:
                    proxy.kill()
            shutil.rmtree(tmp, ignore_errors=True)

    def _run_grouped(self, argv, spec, env):
        """Runs in a new session; on exit or signal the whole group gets TERM, then KILL after a grace period."""
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                cwd=spec.layout.worktree, start_new_session=True, env=env)

        def stop_group(sig):
            try:
                os.killpg(proc.pid, sig)
            except (ProcessLookupError, PermissionError):
                pass

        try:
            with process.signals_raise():
                out, err = proc.communicate(spec.task)
        except (process.Interrupted, KeyboardInterrupt) as e:
            intr = e if isinstance(e, process.Interrupted) else process.Interrupted(signal.SIGINT)
            stop_group(signal.SIGTERM)
            try:
                proc.communicate(timeout=float(os.environ.get("KAPSUL_STOP_GRACE", "10")))
            except subprocess.TimeoutExpired:
                stop_group(signal.SIGKILL)
                proc.communicate()
            raise intr from None
        finally:
            stop_group(signal.SIGKILL)   # orphans left in the group (e.g. a test server) do not survive the run
        return Result(proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"))
