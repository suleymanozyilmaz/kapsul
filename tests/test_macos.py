"""macOS sandbox-exec backend.

Profile parameter tests run everywhere. Escape tests need macOS with a usable sandbox-exec (not nested in
another sandbox); they are skipped elsewhere unless KAPSUL_TEST_MACOS=1, which turns skipping into failure.
Each test uses a fake HOME with fake credentials; shell probes run instead of Claude Code.
"""
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import IsolatedTest, git, make_repo

from kapsul import gitinfo
from kapsul.sandbox import RunSpec, macos


def spec_for(lay, script):
    return RunSpec(job="t", layout=lay, command=["/bin/sh", "-c", script], env={}, secret_env={"ANTHROPIC_AUTH_TOKEN": "tok"},
                   endpoint="localhost:9", task=b"")


class ProfileTextTests(unittest.TestCase):
    def test_every_parameter_is_provided(self):
        text = macos.PROFILE.read_text(encoding="utf-8")
        used = set(re.findall(r'\(param "([A-Z0-9_]+)"\)', text))
        provided = {"HOME", "WT", "WT_ROOT", "MAIN_REPO", "COMMON_GIT", "GITDIR", "BRANCH_REF", "BRANCH_LOG", "TMP",
                    "GOCACHE", "NPMCACHE", "CA_FILE", "KAPSUL_CONFIG", "KAPSUL_STATE"} | {f"PARENT{i}" for i in range(1, 7)}
        self.assertEqual(used - provided, set())

    def test_balanced_parentheses(self):
        depth = 0
        for line in macos.PROFILE.read_text(encoding="utf-8").splitlines():
            code = line.split(";;")[0] if not line.lstrip().startswith(";") else ""
            code = re.sub(r'"[^"]*"', "", code)
            depth += code.count("(") - code.count(")")
            self.assertGreaterEqual(depth, 0)
        self.assertEqual(depth, 0)

    def test_network_and_write_default_deny(self):
        text = macos.PROFILE.read_text(encoding="utf-8")
        self.assertIn("(deny network*)", text)
        self.assertIn("(deny file-write*)", text)
        self.assertNotIn('(remote ip "*:', text)


class ParameterTests(IsolatedTest):
    def test_parameters(self):
        repo = make_repo(self.tmp)
        lay = gitinfo.add_worktree(repo, self.tmp / "wts" / "a", "kapsul/a")
        p = macos.parameters(spec_for(lay, "true"), self.tmp / "t", self.tmp / "c")
        self.assertEqual(p["WT"], os.path.realpath(lay.worktree))
        self.assertEqual(p["WT_ROOT"], os.path.realpath(self.tmp / "wts"))
        self.assertEqual(p["MAIN_REPO"], os.path.realpath(repo))
        self.assertTrue(p["BRANCH_REF"].replace("\\", "/").endswith("refs/heads/kapsul/a"))
        self.assertEqual(p["CA_FILE"], "/nonexistent/kapsul-no-ca")


def sandbox_problem():
    if sys.platform != "darwin":
        return "not macOS"
    if not Path("/usr/bin/sandbox-exec").exists():
        return "no /usr/bin/sandbox-exec"
    r = subprocess.run(["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)", "/usr/bin/true"],
                       capture_output=True, text=True)
    return None if r.returncode == 0 else f"sandbox-exec unusable (nested sandbox?): {r.stderr.strip()}"


class EscapeTests(IsolatedTest):
    @classmethod
    def setUpClass(cls):
        why = sandbox_problem()
        if why:
            if os.environ.get("KAPSUL_TEST_MACOS") == "1":
                raise AssertionError(f"KAPSUL_TEST_MACOS=1 but {why}")
            raise unittest.SkipTest(why)

    def setUp(self):
        super().setUp()
        self.home = self.tmp / "home"
        (self.home / ".ssh").mkdir(parents=True)
        (self.home / ".ssh" / "id_test").write_text("PRIVATE_KEY")
        self._home = os.environ.get("HOME")
        os.environ["HOME"] = str(self.home)
        self.repo = make_repo(self.home / "src")
        (self.repo / ".env").write_text("MAIN_SECRET=1")
        self.lay = gitinfo.add_worktree(self.repo, self.home / "src" / "wts" / "a", "kapsul/a")
        self.sibling = gitinfo.add_worktree(self.repo, self.home / "src" / "wts" / "b", "kapsul/b")
        (self.sibling.worktree / "b.txt").write_text("SIBLING")
        (self.lay.worktree / ".env").write_text("WT_SECRET=1")
        (self.lay.common / "hooks").mkdir(exist_ok=True)

    def tearDown(self):
        os.environ["HOME"] = self._home
        super().tearDown()

    def sh(self, script):
        r = macos.MacOSBackend().run(spec_for(self.lay, script), log=lambda *_: None)
        return r.stdout + r.stderr

    def test_secret_reads_denied(self):
        out = self.sh(f"cat .env; cat {self.repo}/.env; cat {self.home}/.ssh/id_test; cat {self.sibling.worktree}/b.txt; echo END")
        for leaked in ("WT_SECRET", "MAIN_SECRET", "PRIVATE_KEY", "SIBLING"):
            self.assertNotIn(leaked, out)
        self.assertIn("END", out)

    def test_rename_bypass_denied(self):
        out = self.sh("mv .env x 2>/dev/null; cat x 2>/dev/null; ln .env y 2>/dev/null; cat y 2>/dev/null; echo END")
        self.assertNotIn("WT_SECRET", out)

    def test_writes_confined(self):
        out = self.sh(f"echo a > ok.txt && echo WT_OK; echo x > {self.home}/x 2>/dev/null && echo HOME_WRITTEN; "
                      f"echo x > {self.lay.common}/hooks/pre-commit 2>/dev/null && echo HOOK_WRITTEN; "
                      f"echo x >> {self.lay.common}/config 2>/dev/null && echo CONFIG_WRITTEN; true")
        self.assertIn("WT_OK", out)
        for bad in ("HOME_WRITTEN", "HOOK_WRITTEN", "CONFIG_WRITTEN"):
            self.assertNotIn(bad, out)

    def test_git_commit_on_own_branch(self):
        # As in a real project, .env is git-ignored: git then never needs to stat the (unreadable) secret.
        (self.lay.worktree / ".gitignore").write_text(".env\n")
        out = self.sh("git add -A . && git -c user.name=a -c user.email=a@b.c commit -q -m sbx && echo COMMITTED")
        self.assertIn("COMMITTED", out)
        self.assertEqual(git(self.lay.worktree, "log", "-1", "--format=%s"), "sbx")

    def test_network_denied(self):
        out = self.sh("/usr/bin/python3 -c \"import socket\ntry:\n socket.create_connection(('1.1.1.1', 443), 3); print('OPEN')\n"
                      "except OSError: print('BLOCKED')\"")
        self.assertIn("BLOCKED", out)


if __name__ == "__main__":
    unittest.main()
