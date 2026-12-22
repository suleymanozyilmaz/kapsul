"""Docker / Podman backend (Linux, macOS, Windows).

Layout of one run:

    [internal network kapsul-<run>]  (no route out)
        agent container  --HTTPS_PROXY-->  proxy container  --default network-->  Evren gateway only

  - The agent container joins only an `--internal` network: it has no route to the internet or the host.
  - The proxy container (same image, kapsul/proxy.py) sits on that network and on the default one; it tunnels
    CONNECT requests to the Evren endpoint and refuses everything else.
  - Mounts: the working tree at /work (rw); for a linked worktree also the shared git dir at /git-common (rw),
    with hooks/, config, config.worktree and the worktree's commondir/gitdir/.git pointer mounted read-only on top.
    The main repository's working files are never mounted.
  - `.env`, `.env.*` (except `.env.example`) and `secrets/` inside the working tree are hidden behind empty
    read-only mounts.
  - The container runs with all capabilities dropped, no-new-privileges, a read-only root fs, tmpfs /tmp and
    $HOME, and pid/memory limits.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from kapsul import __version__
from kapsul.sandbox import Result, RunSpec, process

PROXY_PORT = 3128
PROXY_ALIAS = "kapsul-proxy"
DATA = Path(__file__).resolve().parent.parent / "data"
SKIP_DIRS = {".git", "node_modules"}
MAX_MASKS = 500


def find_secrets(root: Path):
    """Secret files/dirs inside the working tree to hide: .env, .env.* (not .env.example), secrets/."""
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel = Path(dirpath)
        for d in list(dirnames):
            if d in SKIP_DIRS:
                dirnames.remove(d)
            elif d == "secrets":
                found.append(rel / d)
                dirnames.remove(d)
        for f in filenames:
            if f == ".env" or (f.startswith(".env.") and f != ".env.example"):
                found.append(rel / f)
        if len(found) > MAX_MASKS:
            raise RuntimeError(f"more than {MAX_MASKS} secret files in {root}; refusing to run")
    return found


def container_path(host: Path, worktree: Path) -> str:
    return "/work/" + host.relative_to(worktree).as_posix()


class ContainerBackend:
    def __init__(self, engine="docker"):
        self.engine = engine
        self.exe = shutil.which(engine) or engine
        self.name = engine

    # -- image ----------------------------------------------------------------------------------------------------

    def _run(self, *args, check=True, timeout=None, **kw):
        r = subprocess.run([self.exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, **kw)
        if check and r.returncode != 0:
            raise RuntimeError(f"{self.engine} {' '.join(args[:2])}: {(r.stderr or r.stdout).strip()}")
        return r

    def image_version(self, image):
        r = self._run("image", "inspect", "--format", '{{index .Config.Labels "org.kapsul.version"}}', image,
                      check=False)
        return r.stdout.strip() if r.returncode == 0 else None

    def build_image(self, image, claude_version="latest", pull=False, quiet=False):
        with tempfile.TemporaryDirectory(prefix="kapsul-build-") as ctx:
            shutil.copy(DATA / "Dockerfile", Path(ctx) / "Dockerfile")
            shutil.copy(DATA.parent / "proxy.py", Path(ctx) / "proxy.py")
            args = [self.exe, "build", "-t", image, "--label", f"org.kapsul.version={__version__}",
                    "--build-arg", f"CLAUDE_CODE_VERSION={claude_version}"]
            if pull:
                args.append("--pull")
            r = subprocess.run(args + [ctx], stdout=subprocess.DEVNULL if quiet else None)
            if r.returncode != 0:
                raise RuntimeError(f"image build failed ({self.engine} build exited {r.returncode})")

    def ensure_image(self, image, log=print):
        version = self.image_version(image)
        if version is None:
            if image.split(":")[0] != "kapsul-agent":
                raise RuntimeError(f"image {image} not found; build it (FROM kapsul-agent) or run `kapsul image build`")
            log(f"kapsul: building the agent image {image} (first run only, takes a few minutes)...")
            self.build_image(image)
        elif version and version != __version__ and image.split(":")[0] == "kapsul-agent":
            log(f"kapsul: image {image} was built by kapsul {version}; run `kapsul image build` to update it")

    # -- run ------------------------------------------------------------------------------------------------------

    def user_args(self):
        if sys.platform.startswith("linux"):
            if self.engine == "podman":
                return ["--userns", "keep-id"]
            return ["--user", f"{os.getuid()}:{os.getgid()}"]
        return []   # Docker Desktop / podman machine map file ownership themselves

    def mounts(self, spec: RunSpec, scratch: Path):
        lay = spec.layout
        m = [("bind", lay.worktree, "/work", False)]
        ro_git = []
        if lay.linked:
            m.append(("bind", lay.common, "/git-common", False))
            name = lay.gitdir.relative_to(lay.common).as_posix()
            git_dir = f"/git-common/{name}"
            ro_git += [(lay.common / "hooks", "/git-common/hooks"), (lay.common / "config", "/git-common/config"),
                       (lay.common / "config.worktree", "/git-common/config.worktree"),
                       (lay.gitdir / "commondir", f"{git_dir}/commondir"), (lay.gitdir / "gitdir", f"{git_dir}/gitdir"),
                       (lay.gitdir / "config.worktree", f"{git_dir}/config.worktree"),
                       (lay.worktree / ".git", "/work/.git")]
        else:
            git_dir = "/work/.git"
            ro_git += [(lay.common / "hooks", "/work/.git/hooks"), (lay.common / "config", "/work/.git/config"),
                       (lay.common / "config.worktree", "/work/.git/config.worktree")]
        (lay.common / "hooks").mkdir(exist_ok=True)   # so the read-only mount exists and cannot be created later
        for src, dst in ro_git:
            if src.exists():
                m.append(("bind", src, dst, True))
        empty_dir = scratch / "empty-dir"
        empty_file = scratch / "empty-file"
        empty_dir.mkdir()
        empty_file.write_bytes(b"")
        for secret in find_secrets(lay.worktree):
            m.append(("bind", empty_dir if secret.is_dir() else empty_file, container_path(secret, lay.worktree), True))
        if spec.ca_file:
            m.append(("bind", spec.ca_file, "/etc/kapsul/ca.pem", True))
        return m, git_dir

    def agent_args(self, spec: RunSpec, run_id: str, network: str, scratch: Path):
        mounts, git_dir = self.mounts(spec, scratch)
        env = dict(spec.env)
        env.update({
            "HOME": "/home/agent", "TMPDIR": "/tmp", "CLAUDE_CONFIG_DIR": "/tmp/claude", "CLAUDE_CODE_TMPDIR": "/tmp",
            "HTTPS_PROXY": f"http://{PROXY_ALIAS}:{PROXY_PORT}", "https_proxy": f"http://{PROXY_ALIAS}:{PROXY_PORT}",
            "HTTP_PROXY": f"http://{PROXY_ALIAS}:{PROXY_PORT}", "http_proxy": f"http://{PROXY_ALIAS}:{PROXY_PORT}",
            "NO_PROXY": "localhost,127.0.0.1", "no_proxy": "localhost,127.0.0.1",
            "GOCACHE": "/tmp/go-build", "GOPATH": "/tmp/go", "npm_config_cache": "/tmp/npm",
            "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "safe.directory", "GIT_CONFIG_VALUE_0": "*",
            "GIT_CONFIG_KEY_1": "gc.auto", "GIT_CONFIG_VALUE_1": "0",
        })
        if spec.layout.linked:
            env.update({"GIT_DIR": git_dir, "GIT_WORK_TREE": "/work"})
        if spec.ca_file:
            env["NODE_EXTRA_CA_CERTS"] = "/etc/kapsul/ca.pem"
        args = ["run", "--rm", "-i", "--init", "--name", f"kapsul-agent-{run_id}", "--network", network,
                "--label", f"org.kapsul.run={run_id}", "--label", f"org.kapsul.job={spec.job}",
                "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only",
                "--tmpfs", "/tmp:rw,exec,nosuid,size=4g,mode=1777", "--tmpfs", "/home/agent:rw,nosuid,size=512m,mode=1777",
                "--pids-limit", "1024", "-w", "/work", *self.user_args()]
        if spec.memory:
            args += ["--memory", spec.memory]
        if spec.cpus:
            args += ["--cpus", spec.cpus]
        for kind, src, dst, ro in mounts:
            args += ["--mount", f"type={kind},source={src},target={dst}" + (",readonly" if ro else "")]
        for k, v in env.items():
            args += ["-e", f"{k}={v}"]
        for k in spec.secret_env:
            args += ["-e", k]   # value comes from our environment, never the command line
        return args + [spec.image] + list(spec.command)

    def proxy_args(self, spec: RunSpec, run_id: str):
        return ["run", "-d", "--rm", "--name", f"kapsul-proxy-{run_id}", "--label", f"org.kapsul.run={run_id}",
                "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only", "--memory", "128m",
                "--pids-limit", "64", "--user", "65534:65534", "--entrypoint", "python3", spec.image,
                "/opt/kapsul/proxy.py", "--listen", f"0.0.0.0:{PROXY_PORT}", "--no-parent-watch", spec.endpoint]

    def _wait_proxy(self, name, timeout=20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            r = self._run("logs", name, check=False)
            if "PORT " in r.stdout:
                return
            state = self._run("inspect", "--format", "{{.State.Running}}", name, check=False).stdout.strip()
            if state == "false" or (r.returncode != 0 and "No such" in r.stderr):
                break
            time.sleep(0.2)
        raise RuntimeError(f"proxy container did not start: {self._run('logs', name, check=False).stderr.strip()}")

    def run(self, spec: RunSpec, log=print) -> Result:
        self.ensure_image(spec.image, log)
        run_id = uuid.uuid4().hex[:12]
        network = f"kapsul-{run_id}"
        proxy = f"kapsul-proxy-{run_id}"
        agent = f"kapsul-agent-{run_id}"
        scratch = Path(tempfile.mkdtemp(prefix="kapsul-run-"))
        try:
            self._run("network", "create", "--internal", "--label", f"org.kapsul.run={run_id}", network)
            self._run(*self.proxy_args(spec, run_id))
            self._run("network", "connect", "--alias", PROXY_ALIAS, network, proxy)
            self._wait_proxy(proxy)
            env = dict(os.environ, **spec.secret_env)
            code, out, err = process.run([self.exe, *self.agent_args(spec, run_id, network, scratch)], spec.task,
                                         env=env, stop=lambda p: self._run("stop", "-t", "10", agent, check=False))
            return Result(code, out, err)
        finally:
            for name in (agent, proxy):
                self._run("rm", "-f", name, check=False)
            self._run("network", "rm", network, check=False)
            shutil.rmtree(scratch, ignore_errors=True)

    def cleanup_all(self):
        """Removes leftovers of interrupted runs (containers and networks labelled org.kapsul.run)."""
        ids = self._run("ps", "-aq", "--filter", "label=org.kapsul.run", check=False).stdout.split()
        if ids:
            self._run("rm", "-f", *ids, check=False)
        nets = self._run("network", "ls", "-q", "--filter", "label=org.kapsul.run", check=False).stdout.split()
        if nets:
            self._run("network", "rm", *nets, check=False)
        return len(ids), len(nets)
