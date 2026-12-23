"""Docker/Podman backend.

Unit tests check the generated `docker run` arguments everywhere. The integration tests start real containers
and need a running engine: they are skipped otherwise, unless KAPSUL_TEST_CONTAINER=1 (CI), which turns a
missing engine into a failure. The allowed endpoint is gw.invalid, a name that never resolves, so nothing leaves the
machine.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import IsolatedTest, git, make_repo

from kapsul import claude, gitinfo
from kapsul.sandbox import BackendUnavailable, RunSpec, choose, container, engine_running


IDENTITY = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def spec_for(lay, command=None, **kw):
    return RunSpec(job="t", layout=lay, command=command or ["claude", "-p"], env={"A": "1", **IDENTITY},
                   secret_env={"ANTHROPIC_AUTH_TOKEN": "tok-secret"}, endpoint="gw.invalid:443", task=b"",
                   image=os.environ.get("KAPSUL_TEST_IMAGE", "kapsul-agent:test"), **kw)


def mount_targets(args):
    out = {}
    for i, a in enumerate(args):
        if a == "--mount":
            parts = dict(p.split("=", 1) if "=" in p else (p, True) for p in args[i + 1].split(","))
            out[parts["target"]] = parts
    return out


class EngineRunningTests(unittest.TestCase):
    DOWN = "Cannot connect to the Docker daemon at unix:///x/docker.sock. Is the docker daemon running?\n"

    def fake_docker(self, returncode, stdout, stderr=""):
        """Only docker is installed, and `docker info` answers like this."""
        done = subprocess.CompletedProcess([], returncode, stdout, stderr)
        for p in (mock.patch("kapsul.sandbox.shutil.which", lambda exe: "/bin/docker" if exe == "docker" else None),
                  mock.patch("kapsul.sandbox.subprocess.run", return_value=done)):
            p.start()
            self.addCleanup(p.stop)

    def test_running(self):
        self.fake_docker(0, "24.0.7 linux\n")
        self.assertEqual(engine_running("docker"), (True, "24.0.7"))

    def test_stopped_daemon_with_exit_code_0(self):
        # With --format, docker 24 exits 0 when the daemon is down: a blank version, the error on stderr.
        self.fake_docker(0, " \n", self.DOWN)
        ok, why = engine_running("docker")
        self.assertFalse(ok)
        self.assertIn("installed but not running", why)
        self.assertIn("Cannot connect", why)

    def test_stopped_daemon_with_error_code(self):
        self.fake_docker(1, "", self.DOWN)
        self.assertFalse(engine_running("docker")[0])

    def test_auto_skips_a_stopped_docker(self):
        self.fake_docker(0, " \n", self.DOWN)
        with mock.patch("kapsul.sandbox.macos_available", return_value=(True, "sandbox-exec")):
            self.assertEqual(choose("auto").name, "macos")
        with mock.patch("kapsul.sandbox.macos_available", return_value=(False, "sandbox-exec is macOS only")):
            with self.assertRaisesRegex(BackendUnavailable, "installed but not running"):
                choose("auto")


class SecretScanTests(unittest.TestCase):
    def test_find_secrets(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for f in (".env", ".env.local", ".env.example", "sub/.env.prod", "node_modules/x/.env", "a.env"):
                (root / f).parent.mkdir(parents=True, exist_ok=True)
                (root / f).write_text("x")
            (root / "secrets" / "deep").mkdir(parents=True)
            found = sorted(p.relative_to(root).as_posix() for p in container.find_secrets(root))
            self.assertEqual(found, [".env", ".env.local", "secrets", "sub/.env.prod"])


class ArgsTests(IsolatedTest):
    def setUp(self):
        super().setUp()
        self.repo = make_repo(self.tmp)
        (self.repo / "hooks-src").mkdir()
        self.scratch = self.tmp / "scratch"
        self.scratch.mkdir()

    def test_linked_worktree_args(self):
        lay = gitinfo.add_worktree(self.repo, self.tmp / "wt", "kapsul/a")
        (lay.worktree / ".env").write_text("SECRET=1")
        (lay.common / "hooks").mkdir(exist_ok=True)
        b = container.ContainerBackend("docker")
        args = b.agent_args(spec_for(lay), "rid", "kapsul-rid", self.scratch)
        joined = " ".join(args)
        self.assertNotIn("tok-secret", joined)
        self.assertIn("ANTHROPIC_AUTH_TOKEN", args)           # passed by name only
        for flag in ("--read-only", "--init", "no-new-privileges"):
            self.assertIn(flag, args)
        self.assertEqual(args[args.index("--cap-drop") + 1], "ALL")
        self.assertEqual(args[args.index("--network") + 1], "kapsul-rid")
        m = mount_targets(args)
        self.assertNotIn("readonly", m["/work"])
        self.assertNotIn("readonly", m["/git-common"])
        for ro in ("/git-common/hooks", "/git-common/config", "/work/.git", "/work/.env",
                   "/git-common/worktrees/wt/commondir", "/git-common/worktrees/wt/gitdir"):
            self.assertIn("readonly", m[ro], ro)
        self.assertIn("GIT_DIR=/git-common/worktrees/wt", args)
        self.assertNotIn(str(self.repo), [p["source"] for t, p in m.items() if t != "/git-common"])
        self.assertEqual(args[-2:], ["claude", "-p"])

    def test_plain_clone_args(self):
        git(self.repo, "checkout", "-q", "-b", "feature")
        lay = gitinfo.layout(self.repo)
        args = container.ContainerBackend("docker").agent_args(spec_for(lay), "rid", "net", self.scratch)
        m = mount_targets(args)
        self.assertIn("readonly", m["/work/.git/hooks"])
        self.assertIn("readonly", m["/work/.git/config"])
        self.assertNotIn("/git-common", m)
        self.assertFalse(any(a.startswith("GIT_DIR=") for a in args))

    def test_proxy_args(self):
        lay = gitinfo.layout(self.repo)
        args = container.ContainerBackend("docker").proxy_args(spec_for(lay), "rid")
        self.assertEqual(args[-1], "gw.invalid:443")
        self.assertIn("--read-only", args)
        self.assertNotIn("--network", args)   # default network: the only container with a way out


def engine_or_skip():
    for engine in ("docker", "podman"):
        if engine_running(engine)[0]:
            return engine
    if os.environ.get("KAPSUL_TEST_CONTAINER") == "1":
        raise AssertionError("KAPSUL_TEST_CONTAINER=1 but no running docker/podman")
    raise unittest.SkipTest("no running docker/podman")


class ContainerIntegrationTests(IsolatedTest):
    """Runs shell probes in the real agent container instead of Claude Code."""

    @classmethod
    def setUpClass(cls):
        cls.engine = engine_or_skip()
        cls.backend = container.ContainerBackend(cls.engine)
        image = os.environ.get("KAPSUL_TEST_IMAGE", "kapsul-agent:test")
        if cls.backend.image_version(image) is None:
            cls.backend.build_image(image, quiet=True)

    def setUp(self):
        super().setUp()
        self.repo = make_repo(self.tmp)
        (self.repo / ".env").write_text("MAIN_SECRET=1\n")
        self.lay = gitinfo.add_worktree(self.repo, self.tmp / "wt", "kapsul/it")
        (self.lay.worktree / ".env").write_text("WT_SECRET=1\n")
        (self.lay.worktree / ".env.example").write_text("EXAMPLE=1\n")
        (self.lay.common / "hooks").mkdir(exist_ok=True)

    def sh(self, script):
        res = self.backend.run(spec_for(self.lay, command=["sh", "-c", script]), log=lambda *_: None)
        return res.returncode, res.stdout + res.stderr

    def test_secrets_hidden_example_visible(self):
        code, out = self.sh("cat /work/.env; echo; cat /work/.env.example")
        self.assertNotIn("WT_SECRET", out)
        self.assertIn("EXAMPLE=1", out)
        # The main repository's working files (and its .env) are not mounted anywhere.
        code, out = self.sh("grep -rl MAIN_SECRET /work /git-common /home /tmp 2>/dev/null; echo END")
        self.assertEqual(out.strip(), "END")

    def test_git_commit_works_hooks_and_config_read_only(self):
        code, out = self.sh("echo hi > f.txt && git add f.txt && git commit -q -m it && echo COMMITTED; "
                            "echo x > /git-common/hooks/pre-commit 2>/dev/null && echo HOOK_WRITTEN; "
                            "echo x >> /git-common/config 2>/dev/null && echo CONFIG_WRITTEN; "
                            "echo x > /work/.git 2>/dev/null && echo POINTER_WRITTEN; true")
        self.assertIn("COMMITTED", out)
        for bad in ("HOOK_WRITTEN", "CONFIG_WRITTEN", "POINTER_WRITTEN"):
            self.assertNotIn(bad, out)
        self.assertEqual(git(self.lay.worktree, "log", "-1", "--format=%s"), "it")
        self.assertFalse((self.lay.common / "hooks" / "pre-commit").exists())

    def test_network_only_through_proxy(self):
        code, out = self.sh(
            "python3 - <<'EOF'\n"
            "import os, socket\n"
            "def probe(host, port):\n"
            "    try:\n"
            "        s = socket.create_connection((host, port), 3); s.close(); return 'open'\n"
            "    except OSError as e:\n"
            "        return 'blocked'\n"
            "print('DIRECT', probe('1.1.1.1', 443))\n"
            "s = socket.create_connection(('kapsul-proxy', 3128), 3)\n"
            "s.sendall(b'CONNECT example.org:443 HTTP/1.1\\r\\n\\r\\n')\n"
            "print('PROXY', s.recv(100).split(b'\\r\\n')[0].decode())\n"
            "EOF")
        self.assertIn("DIRECT blocked", out)
        self.assertIn("PROXY HTTP/1.1 403", out)

    def test_root_fs_read_only_and_no_caps(self):
        code, out = self.sh("touch /usr/x 2>/dev/null && echo ROOT_WRITABLE; grep CapEff /proc/self/status; "
                            "touch /tmp/ok && echo TMP_OK")
        self.assertNotIn("ROOT_WRITABLE", out)
        self.assertIn("CapEff:\t0000000000000000", out)
        self.assertIn("TMP_OK", out)

    def test_token_reaches_agent_via_environment(self):
        code, out = self.sh('test "$ANTHROPIC_AUTH_TOKEN" = tok-secret && echo TOKEN_OK')
        self.assertIn("TOKEN_OK", out)

    def test_cleanup_leaves_nothing(self):
        self.sh("true")
        r = subprocess.run([self.backend.exe, "ps", "-aq", "--filter", "label=org.kapsul.run"],
                           capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()
