"""Queue and review flow with a simulated agent (no model, no sandbox): attempts are faked by committing in a
real git worktree, checks by a scripted result."""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from helpers import IsolatedTest, git, make_repo

from kapsul import config, gitinfo, review, tasks, workqueue


class Agent:
    """Scripted behaviour per attempt: 'commit', 'nothing', 'error' or 'security'."""

    def __init__(self, test, script):
        self.test, self.script, self.prompts, self.models = test, list(script), [], []

    def __call__(self, st, cfg, model, prompt, log_file, backend=""):
        self.prompts.append(prompt)
        self.models.append(model)
        action = self.script.pop(0)
        if not st.get("worktree"):
            lay = gitinfo.add_worktree(st["main_repo"], self.test.tmp / "wts" / st["task"]["id"],
                                       f"kapsul/{st['task']['id']}", st["base_sha"])
            st["worktree"], st["branch"] = str(lay.worktree), lay.branch
        code = {"error": 1, "security": 5}.get(action, 0)
        if action == "commit":
            wt = Path(st["worktree"])
            n = len(list(wt.glob("change*.txt")))
            (wt / f"change{n}.txt").write_text("x")
            git(wt, "add", ".")
            git(wt, "commit", "-q", "-m", f"change {n}")
        a = {"model": model, "exit_code": code, "counted": 100, "result": f"SUMMARY: did {action}", "log": str(log_file)}
        st.setdefault("attempts", []).append(a)
        return a


class QueueTests(IsolatedTest):
    def setUp(self):
        super().setUp()
        self.repo = make_repo(self.tmp)
        self.cfg = config.Config()
        self.out = []

    def plan(self, *specs):
        ts = [tasks.Task(id=i, title=f"task {i}", labels=list(l), order=n) for n, (i, l) in enumerate(specs)]
        return tasks.plan(ts, self.cfg)

    def go(self, plan, agent, checks=()):
        checks = list(checks)
        fake_check = lambda wt, cmd, cfg: checks.pop(0) if checks else {"command": "t", "code": 0, "output": "ok"}
        with mock.patch.object(workqueue, "attempt", agent), mock.patch.object(workqueue, "run_check", fake_check):
            todo = workqueue.enqueue(plan, self.repo, "HEAD", say=self.out.append)
            workqueue.run(todo, self.cfg, say=self.out.append)
        return {s["task"]["id"]: s for s in workqueue.all_states(self.repo)}

    def test_ready_claude_and_priority_order(self):
        agent = Agent(self, ["commit", "commit"])
        self.cfg.max_concurrent = 1
        states = self.go(self.plan(("low", ["p3"]), ("arch", ["architecture"]), ("hot", ["p0", "bug"])), agent)
        self.assertEqual({k: v["status"] for k, v in states.items()}, {"low": "ready", "arch": "claude", "hot": "ready"})
        self.assertIn("task hot", agent.prompts[0])          # p0 first
        self.assertEqual(states["hot"]["commits"], 1)

    def test_retry_with_check_output_then_ready(self):
        agent = Agent(self, ["commit", "commit"])
        states = self.go(self.plan(("a", [])), agent,
                         checks=[{"command": "make test", "code": 2, "output": "FAIL: test_parse"},
                                 {"command": "make test", "code": 0, "output": "ok"}])
        self.assertEqual(states["a"]["status"], "ready")
        self.assertIn("FAIL: test_parse", agent.prompts[1])
        self.assertEqual(len(states["a"]["attempts"]), 2)

    def test_escalation_then_failed(self):
        self.cfg.escalate_model = "bigger-model"
        agent = Agent(self, ["commit", "commit", "commit"])
        bad = {"command": "t", "code": 1, "output": "boom"}
        states = self.go(self.plan(("a", [])), agent, checks=[dict(bad), dict(bad), dict(bad)])
        self.assertEqual(states["a"]["status"], "failed")
        self.assertEqual(agent.models, [self.cfg.model, self.cfg.model, "bigger-model"])

    def test_no_changes(self):
        states = self.go(self.plan(("a", [])), Agent(self, ["nothing"]))
        self.assertEqual(states["a"]["status"], "no-changes")

    def test_error_without_commit_retries(self):
        states = self.go(self.plan(("a", [])), Agent(self, ["error", "commit"]))
        self.assertEqual(states["a"]["status"], "ready")

    def test_security_stops(self):
        agent = Agent(self, ["security"])
        states = self.go(self.plan(("a", [])), agent)
        self.assertEqual(states["a"]["status"], "security")
        self.assertEqual(len(agent.models), 1)

    def test_handled_tasks_skipped_unless_redo(self):
        plan = self.plan(("a", []))
        self.go(plan, Agent(self, ["commit"]))
        agent = Agent(self, ["commit"])
        self.go(plan, agent)
        self.assertEqual(agent.models, [])
        with mock.patch.object(workqueue, "attempt", agent), \
             mock.patch.object(workqueue, "run_check", lambda *a: {"command": "t", "code": 0, "output": ""}):
            todo = workqueue.enqueue(plan, self.repo, "HEAD", redo={"a"})
            workqueue.run(todo, self.cfg, say=self.out.append)
        self.assertEqual(len(agent.models), 1)
        st = workqueue.load_state(self.repo, "a")
        self.assertEqual(len(st["attempts"]), 1)          # started over: old attempts and branch are gone
        self.assertEqual(st["commits"], 1)

    def test_detect_check(self):
        wt = self.tmp / "p"
        wt.mkdir()
        self.assertEqual(workqueue.detect_check(wt), "")
        (wt / "go.mod").write_text("module x")
        self.assertEqual(workqueue.detect_check(wt), "go test ./...")
        (wt / "Makefile").write_text("build:\n\ttrue\ntest:\n\ttrue\n")
        self.assertEqual(workqueue.detect_check(wt), "make test")
        wt2 = self.tmp / "n"
        wt2.mkdir()
        (wt2 / "package.json").write_text(json.dumps({"scripts": {"test": "jest"}}))
        self.assertEqual(workqueue.detect_check(wt2), "npm test")


class ReviewTests(QueueTests):
    def ready_task(self):
        self.go(self.plan(("a", ["bug"])), Agent(self, ["commit"]))
        return review.get(self.repo, "a")

    def test_pack(self):
        st = self.ready_task()
        text = review.pack(st)
        for part in ("# Review: a - task a", "status: **ready**", "SUMMARY: did commit", "## Check: passed",
                     "change0.txt", "```diff"):
            self.assertIn(part, text)

    def test_pack_flags_ci_files(self):
        st = self.ready_task()
        wt = Path(st["worktree"])
        (wt / ".github" / "workflows").mkdir(parents=True)
        (wt / ".github" / "workflows" / "x.yml").write_text("on: push")
        git(wt, "add", ".")
        git(wt, "commit", "-q", "-m", "ci")
        self.assertIn("## Attention", review.pack(review.get(self.repo, "a")))

    def test_approve_without_pr(self):
        st = self.ready_task()
        self.assertEqual(review.approve(st, open_pr=False), "")
        self.assertEqual(review.get(self.repo, "a")["status"], "done")

    def test_approve_opens_draft_pr(self):
        st = self.ready_task()
        calls = []

        real_git = gitinfo.git

        def fake_git(*args, **kw):
            calls.append(args)
            if args[0] == "push":
                return ""
            return "main" if args[:2] == ("rev-parse", "--abbrev-ref") else real_git(*args, **kw)

        pr = mock.Mock(returncode=0, stdout="https://github.com/o/r/pull/9\n", stderr="")
        fake_sp = mock.Mock(run=mock.Mock(return_value=pr))
        with mock.patch("shutil.which", return_value="gh"), mock.patch.object(gitinfo, "git", fake_git), \
             mock.patch.object(review, "subprocess", fake_sp):
            url = review.approve(st)
        run = fake_sp.run
        self.assertEqual(url, "https://github.com/o/r/pull/9")
        self.assertIn(("push", "-u", "origin", "kapsul/a"), calls)
        cmd = run.call_args[0][0]
        self.assertIn("--draft", cmd)
        self.assertEqual(cmd[cmd.index("--base") + 1], "main")
        self.assertEqual(review.get(self.repo, "a")["status"], "pr")

    def test_reject_runs_one_more_round_with_feedback(self):
        st = self.ready_task()
        agent = Agent(self, ["commit"])
        with mock.patch.object(workqueue, "attempt", agent), \
             mock.patch.object(workqueue, "run_check", lambda *a: {"command": "t", "code": 0, "output": ""}):
            review.reject(st, "Rename change0.txt to final.txt", self.cfg, model="glm")
        self.assertIn("Rename change0.txt", agent.prompts[0])
        self.assertEqual(agent.models, ["glm"])
        self.assertEqual(review.get(self.repo, "a")["status"], "ready")
        self.assertIn("## Reviewer feedback", review.pack(review.get(self.repo, "a")))
        self.assertIn("1. Rename change0.txt to final.txt", review.pack(review.get(self.repo, "a")))
        with self.assertRaises(review.ReviewError):
            review.reject(st, "", self.cfg)

    def test_drop_clean(self):
        st = self.ready_task()
        wt = st["worktree"]
        review.close(st, "dropped", clean=True)
        self.assertFalse(Path(wt).exists())
        self.assertEqual(git(self.repo, "branch", "--list", "kapsul/a"), "")


class AttemptTests(IsolatedTest):
    def test_attempt_runs_child_and_reads_report(self):
        repo = make_repo(self.tmp)
        st = workqueue.new_state(tasks.Task(id="a", title="t"), "m1", repo, "HEAD", git(repo, "rev-parse", "HEAD"))

        def fake_run(cmd, **kw):
            Path(cmd[cmd.index("--result-file") + 1]).write_text(json.dumps(
                {"worktree": "/wt/a", "branch": "kapsul/a", "counted": 42, "turns": 3, "result": "SUMMARY: x"}))
            self.assertEqual(kw["input"], "the prompt")
            self.assertEqual(cmd[cmd.index("--model") + 1], "m1")
            self.assertIn("--repo", cmd)
            return mock.Mock(returncode=0)

        with mock.patch("subprocess.run", fake_run):
            a = workqueue.attempt(st, config.Config(), "m1", "the prompt", self.tmp / "a.log")
        self.assertEqual((a["counted"], st["worktree"], st["branch"]), (42, "/wt/a", "kapsul/a"))


if __name__ == "__main__":
    unittest.main()
