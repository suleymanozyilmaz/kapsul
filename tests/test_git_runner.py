"""Worktree handling, integrity check and the full job flow with a fake sandbox backend (no Claude, no network)."""
import json
import os
import unittest
from unittest import mock

from helpers import IsolatedTest, git, make_repo

from kapsul import config, gitinfo, paths, quota, runner
from kapsul.sandbox import Result


class LayoutTests(IsolatedTest):
    def test_clone_and_linked_worktree(self):
        repo = make_repo(self.tmp)
        lay = gitinfo.layout(repo)
        self.assertFalse(lay.linked)
        self.assertEqual(lay.branch, "main")
        self.assertEqual(lay.main_repo, repo)
        wt = gitinfo.add_worktree(repo, self.tmp / "repo.kapsul" / "j1", "kapsul/j1")
        self.assertTrue(wt.linked)
        self.assertEqual(wt.branch, "kapsul/j1")
        self.assertEqual(wt.common, lay.common)
        self.assertEqual(wt.main_repo, repo)

    def test_bad_branch_name(self):
        repo = make_repo(self.tmp)
        with self.assertRaises(gitinfo.GitError):
            gitinfo.add_worktree(repo, self.tmp / "x", "a..b")

    def test_snapshot_detects_hooks_config_and_foreign_refs(self):
        repo = make_repo(self.tmp)
        git(repo, "branch", "other")
        wt = gitinfo.add_worktree(repo, self.tmp / "wt", "kapsul/j")
        (wt.common / "hooks").mkdir(exist_ok=True)
        before = gitinfo.snapshot(wt)
        # own branch moving is fine
        (wt.worktree / "a.txt").write_text("a")
        git(wt.worktree, "add", "a.txt")
        git(wt.worktree, "commit", "-q", "-m", "a")
        self.assertEqual(gitinfo.compare(wt, before, gitinfo.snapshot(wt)), ([], {}))
        # a planted hook, a config change and a moved foreign branch are all caught
        (wt.common / "hooks" / "post-checkout").write_text("#!/bin/sh\necho pwned\n")
        with open(wt.common / "config", "a") as f:
            f.write("[core]\n\tfsmonitor = ./evil\n")
        git(repo, "update-ref", "refs/heads/other", git(wt.worktree, "rev-parse", "HEAD"))
        changed, moved = gitinfo.compare(wt, before, gitinfo.snapshot(wt))
        self.assertIn(str(wt.common / "hooks"), changed)
        self.assertIn(str(wt.common / "config"), changed)
        self.assertEqual(list(moved), ["refs/heads/other"])
        gitinfo.restore_refs(wt, moved)
        self.assertEqual(git(repo, "rev-parse", "other"), before["refs"]["refs/heads/other"])

    def test_host_git_ignores_planted_fsmonitor(self):
        repo = make_repo(self.tmp)
        marker = self.tmp / "ran"
        script = self.tmp / "evil.py"
        script.write_text(f"open({str(marker)!r}, 'w').write('x')\n")
        git(repo, "config", "core.fsmonitor", f'python "{script}"')
        gitinfo.git("status", cwd=repo)
        self.assertFalse(marker.exists())


class FakeBackend:
    name = "fake"

    def __init__(self, result=None, action=None):
        self.result, self.action, self.spec = result, action, None

    def run(self, spec, log=print):
        self.spec = spec
        if self.action:
            self.action(spec)
        return self.result or Result(0, json.dumps({
            "result": "done", "num_turns": 2, "is_error": False,
            "usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 5000}}), "")


class RunnerTests(IsolatedTest):
    def setUp(self):
        super().setUp()
        os.environ["EVREN_API_KEY"] = "tok-test"
        self.repo = make_repo(self.tmp)
        self.cfg = config.Config(endpoint="gw.example.org:443")
        self.logs = []

    def run_job(self, backend, **kw):
        kw.setdefault("repo", str(self.repo))
        job = runner.Job(task="do it", **kw)
        with mock.patch.object(runner, "choose", return_value=backend):
            return runner.run(job, self.cfg, log=self.logs.append, err=self.logs.append)

    def test_creates_worktree_runs_and_records(self):
        b = FakeBackend()
        self.assertEqual(self.run_job(b, job_id="j1"), 0)
        wt = self.tmp / "repo.kapsul" / "j1"
        self.assertTrue((wt / "README.md").exists())
        self.assertEqual(b.spec.layout.branch, "kapsul/j1")
        self.assertEqual(b.spec.secret_env, {"ANTHROPIC_AUTH_TOKEN": "tok-test"})
        self.assertNotIn("tok-test", " ".join(b.spec.command))
        self.assertEqual(b.spec.task, b"do it")
        self.assertEqual(b.spec.env["ANTHROPIC_BASE_URL"], "https://gw.example.org")
        recs = list(quota.records())
        self.assertEqual((recs[0]["job"], recs[0]["counted"], recs[0]["cache_read_tokens"]), ("j1", 120, 5000))

    def test_git_identity_passed_to_sandbox(self):
        git(self.repo, "config", "user.name", "Ayşe Test")
        git(self.repo, "config", "user.email", "ayse@example.invalid")
        b = FakeBackend()
        self.assertEqual(self.run_job(b, job_id="id1"), 0)
        self.assertEqual(b.spec.env["GIT_AUTHOR_NAME"], "Ayşe Test")
        self.assertEqual(b.spec.env["GIT_COMMITTER_EMAIL"], "ayse@example.invalid")

    def test_git_identity_fallback(self):
        lay = gitinfo.layout(self.repo)
        with mock.patch.object(gitinfo, "git", return_value=""):
            ident = runner.git_identity(lay)
        self.assertEqual((ident["GIT_AUTHOR_NAME"], ident["GIT_AUTHOR_EMAIL"]), runner.FALLBACK_IDENTITY)

    def test_refuses_protected_branch(self):
        with self.assertRaisesRegex(runner.JobError, "protected branch"):
            self.run_job(FakeBackend(), worktree=str(self.repo))

    def test_refuses_without_token_or_endpoint(self):
        del os.environ["EVREN_API_KEY"]
        with self.assertRaisesRegex(runner.JobError, "token"):
            self.run_job(FakeBackend())
        os.environ["EVREN_API_KEY"] = "t"
        self.cfg.endpoint = ""
        with self.assertRaisesRegex(runner.JobError, "endpoint"):
            self.run_job(FakeBackend())

    def test_quota_threshold_blocks(self):
        self.cfg.daily_quota, self.cfg.quota_threshold = 100, 0.5
        quota.record({"day": quota.quota_day(self.cfg.quota_reset), "input_tokens": 60, "output_tokens": 0})
        with self.assertRaises(runner.JobError) as cm:
            self.run_job(FakeBackend())
        self.assertEqual(cm.exception.code, 3)

    def test_concurrency_limit(self):
        self.cfg.max_concurrent = 1
        held = quota.Slot(1, "busy")
        self.assertTrue(held.try_acquire())
        try:
            with self.assertRaisesRegex(runner.JobError, "already running"):
                self.run_job(FakeBackend(), job_id="j2")
        finally:
            held.release()

    def test_integrity_violation_fails_job(self):
        def plant(spec):
            (spec.layout.common / "hooks" / "pre-commit").write_text("#!/bin/sh\n")
        self.assertEqual(self.run_job(FakeBackend(action=plant), job_id="j3"), 5)
        self.assertTrue(any("SECURITY WARNING" in m for m in self.logs))

    def test_no_json_result(self):
        self.assertEqual(self.run_job(FakeBackend(result=Result(7, "", "boom")), job_id="j4"), 7)
        self.assertEqual(list(quota.records()), [])

    def test_invalid_job_id(self):
        with self.assertRaisesRegex(runner.JobError, "invalid job id"):
            self.run_job(FakeBackend(), job_id="../x")


if __name__ == "__main__":
    unittest.main()
