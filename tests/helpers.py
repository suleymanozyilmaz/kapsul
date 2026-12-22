"""Shared test helpers: an isolated kapsul home and throwaway git repositories. No test touches the real
~/.config, a real token, the network beyond loopback, or the real Claude Code."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

GIT_ID = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false"]


def git(cwd, *args):
    return subprocess.run(["git", *GIT_ID, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def make_repo(root: Path, name="repo", branch="main") -> Path:
    repo = root / name
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", branch)
    (repo / "README.md").write_text("hello\n", encoding="utf-8")
    git(repo, "add", "README.md")
    git(repo, "commit", "-q", "-m", "init")
    return repo


class IsolatedTest(unittest.TestCase):
    """Points every kapsul directory into a temp dir and clears Evren variables."""

    ENV_KEYS = ("KAPSUL_CONFIG_DIR", "KAPSUL_STATE_DIR", "KAPSUL_CACHE_DIR", "KAPSUL_USAGE_LOG", "EVREN_API",
                "EVREN_API_KEY", "EVREN_ENDPOINT", "EVREN_UC", "EVREN_MODEL", "EVREN_DAILY_QUOTA",
                "EVREN_QUOTA_THRESHOLD", "KAPSUL_BACKEND", "KAPSUL_IMAGE", "KAPSUL_CA_FILE")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kapsul-test-")).resolve()
        self._saved = {k: os.environ.get(k) for k in self.ENV_KEYS}
        for k in self.ENV_KEYS:
            os.environ.pop(k, None)
        os.environ["KAPSUL_CONFIG_DIR"] = str(self.tmp / "config")
        os.environ["KAPSUL_STATE_DIR"] = str(self.tmp / "state")
        os.environ["KAPSUL_CACHE_DIR"] = str(self.tmp / "cache")

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)
