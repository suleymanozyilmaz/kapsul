"""Review side of the queue: the compact package Claude reads, and the approve / reject / drop decisions.

The package is the token saver: instead of exploring the repository, the reviewer reads the task, the agent's
own report, the check result and the diff, capped in size.
"""
import shutil
import subprocess
from pathlib import Path

from kapsul import gitinfo, tasks as tasks_mod, workqueue

DIFF_LIMIT = 40_000
BODY_LIMIT = 3_000


class ReviewError(Exception):
    pass


def get(main_repo, task_id):
    st = workqueue.load_state(main_repo, task_id)
    if not st:
        raise ReviewError(f"unknown task {task_id!r}; see `kapsul review list`")
    return st


def pack(st) -> str:
    t = workqueue.task_of(st)
    main_repo, branch = Path(st["main_repo"]), st.get("branch") or f"kapsul/{t.id}"
    attempts = st.get("attempts") or []
    last = attempts[-1] if attempts else {}
    tokens = sum(int(a.get("counted") or 0) for a in attempts)
    out = [f"# Review: {t.id} - {t.title}", "",
           f"- status: **{st['status']}**  |  labels: {', '.join(t.labels) or '-'}  |  source: {t.ref or t.source}",
           f"- model(s): {', '.join(dict.fromkeys(a['model'] for a in attempts)) or st['model']}  |  attempts: "
           f"{len(attempts)}  |  Evren tokens: {tokens:,}",
           f"- branch: `{branch}` on `{st['base_ref']}` ({st['base_sha'][:10]})  |  worktree: `{st.get('worktree', '-')}`",
           "", "## Task", "", (t.body.strip() or "(no description)")[:BODY_LIMIT], ""]
    if st.get("feedback"):
        out += ["## Reviewer feedback (already sent to the model; changes it asked for are expected)", ""]
        out += [f"{i}. {f}" for i, f in enumerate(st["feedback"], 1)] + [""]
    if st["status"] == "claude":
        out += ["Routed to Claude by a label rule: nothing was delegated. Do this task yourself.", ""]
        return "\n".join(out)
    if last:
        out += ["## Agent report (last attempt)", "", last.get("result", "").strip() or "(empty)", ""]
        if st["status"] in ("failed", "security") and last.get("log"):
            out += [f"Full log of the last attempt: `{last['log']}`", ""]
        chk = last.get("check")
        if chk:
            state = "skipped" if chk.get("skipped") else ("passed" if chk["code"] == 0 else f"FAILED (exit {chk['code']})")
            out += [f"## Check: {state}", ""]
            if not chk.get("skipped"):
                out += [f"`{chk['command']}`", "", "```", chk["output"].strip()[-2000:], "```", ""]
    if len(attempts) > 1:
        out += ["## Attempts", ""] + [
            f"{i}. {a['model']}: exit {a['exit_code']}, check "
            f"{'-' if not a.get('check') else a['check']['code']}, {int(a.get('counted') or 0):,} tokens"
            for i, a in enumerate(attempts, 1)] + [""]
    log = gitinfo.git("log", "--format=%h %s", f"{st['base_sha']}..{branch}", cwd=main_repo, check=False)
    stat = gitinfo.git("diff", "--stat", f"{st['base_sha']}...{branch}", cwd=main_repo, check=False)
    diff = gitinfo.git("diff", f"{st['base_sha']}...{branch}", cwd=main_repo, check=False)
    out += ["## Commits", "", "```", log or "(none)", "```", "", "## Diff", "", "```", stat or "(empty)", "```", ""]
    if diff:
        cut = len(diff) > DIFF_LIMIT
        out += ["```diff", diff[:DIFF_LIMIT], "```"]
        if cut:
            out.append(f"\n(diff cut at {DIFF_LIMIT:,} of {len(diff):,} characters; see the worktree for the rest)")
    sensitive = [f for f in gitinfo.git("diff", "--name-only", f"{st['base_sha']}...{branch}", cwd=main_repo,
                                       check=False).splitlines()
                 if Path(f).name in (".gitattributes", ".gitmodules") or f.startswith((".github/", ".gitlab-ci", ".claude/"))]
    if sensitive:
        out += ["", "## Attention", "", "These changed files can affect CI or tooling outside the sandbox: " +
                ", ".join(sensitive)]
    return "\n".join(out)


def pr_body(st) -> str:
    t = workqueue.task_of(st)
    last = (st.get("attempts") or [{}])[-1]
    lines = [last.get("result", "").strip() or t.title, ""]
    if t.source == "github" and t.number:
        lines.append(f"Fixes #{t.number}")
    models = ", ".join(dict.fromkeys(a["model"] for a in st.get("attempts") or []))
    lines.append(f"\n<sub>Prepared with kapsul (model: {models or st['model']}).</sub>")
    return "\n".join(lines)


def approve(st, open_pr=True, remote="origin"):
    """Pushes the branch and opens a draft PR (GitHub, via gh). Returns the PR URL or ""."""
    if st["status"] not in ("ready", "failed", "no-changes"):
        raise ReviewError(f"task is '{st['status']}'; only ready/failed/no-changes tasks can be approved")
    main_repo, branch = Path(st["main_repo"]), st.get("branch")
    if not branch or workqueue.commits_since(main_repo, st["base_sha"], branch) == 0:
        raise ReviewError("the branch has no commits to propose")
    url = ""
    if open_pr:
        if not shutil.which("gh"):
            raise ReviewError("GitHub CLI (gh) not found; use --no-pr to only mark the task approved")
        gitinfo.git("push", "-u", remote, branch, cwd=main_repo)   # hardened: no hooks run
        base = st["base_ref"] if st["base_ref"] != "HEAD" else gitinfo.git(
            "rev-parse", "--abbrev-ref", "HEAD", cwd=main_repo)
        t = workqueue.task_of(st)
        r = subprocess.run(["gh", "pr", "create", "--draft", "--head", branch, "--base", base, "--title", t.title,
                            "--body", pr_body(st)], cwd=main_repo, capture_output=True, text=True, encoding="utf-8")
        if r.returncode != 0:
            raise ReviewError(f"gh pr create failed: {r.stderr.strip()}")
        url = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
    st["status"] = "pr" if url else "done"
    st["pr"] = url
    workqueue.save_state(main_repo, st)
    return url


def reject(st, feedback, cfg, model="", say=print, backend=""):
    """Sends the task back to an Evren model with the reviewer's feedback, then checks it again."""
    if not feedback.strip():
        raise ReviewError("feedback is required: tell the model exactly what to change")
    if st["status"] in ("pr", "done", "dropped", "claude", "security"):
        raise ReviewError(f"task is '{st['status']}' and cannot be sent back")
    if model:
        if tasks_mod.is_claude(model):
            raise ReviewError("to do it yourself, use `kapsul review done` after finishing it in the session")
        st["model"] = model
    st.setdefault("feedback", []).append(feedback.strip())
    old = cfg.retries
    cfg.retries = 0          # one round for the feedback; a failing check then comes back to the reviewer
    try:
        workqueue.work(st, cfg, feedback=feedback, say=say, backend=backend)
    finally:
        cfg.retries = old
        workqueue.save_state(Path(st["main_repo"]), st)


def close(st, status, clean=False):
    """Marks a task done or dropped; with clean=True also removes its worktree and branch."""
    main_repo = Path(st["main_repo"])
    if clean and st.get("worktree"):
        gitinfo.git("worktree", "remove", "--force", st["worktree"], cwd=main_repo, check=False)
        if st.get("branch") and st["status"] != "pr":
            gitinfo.git("branch", "-D", st["branch"], cwd=main_repo, check=False)
    st["status"] = status
    workqueue.save_state(main_repo, st)
