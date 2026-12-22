"""Work queue: delegate routed tasks to Evren models, check the result in the sandbox, retry, escalate.

Each task gets its own branch kapsul/<task-id> and worktree. A task ends in one of these states:

    claude      routed to Claude by a label rule: not delegated, Claude does it in the session
    ready       the agent committed and the check passed (or no check is configured): waiting for review
    no-changes  the agent made no commits (it should have explained why): Claude decides
    failed      retries (and escalation) did not produce a passing result: Claude decides
    security    the integrity check fired (git metadata changed): inspect before touching the worktree
    pr          approved; a draft PR was opened
    done / dropped   closed by the reviewer

State lives in <state dir>/queue/<repo>/<task-id>.json, outside the repository and outside every sandbox.
"""
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from kapsul import gitinfo, paths, runner, tasks as tasks_mod

OPEN = ("ready", "no-changes", "failed", "claude", "security")
LOCK = threading.Lock()


# --- state ---------------------------------------------------------------------------------------------------------

def repo_key(main_repo: Path) -> str:
    p = str(Path(main_repo).resolve())
    return f"{Path(p).name}-{hashlib.sha1(p.encode('utf-8')).hexdigest()[:10]}"


def state_dir(main_repo) -> Path:
    return paths.state_dir() / "queue" / repo_key(main_repo)


def load_state(main_repo, task_id):
    f = state_dir(main_repo) / f"{task_id}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def save_state(main_repo, st):
    d = state_dir(main_repo)
    d.mkdir(parents=True, exist_ok=True)
    st["updated"] = datetime.datetime.now().isoformat(timespec="seconds")
    tmp = d / f"{st['task']['id']}.json.tmp"
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, d / f"{st['task']['id']}.json")


def all_states(main_repo):
    d = state_dir(main_repo)
    out = []
    for f in sorted(d.glob("*.json")) if d.exists() else []:
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except ValueError:
            pass
    return out


def task_of(st) -> tasks_mod.Task:
    return tasks_mod.Task(**st["task"])


# --- check ---------------------------------------------------------------------------------------------------------

def detect_check(worktree: Path) -> str:
    """A test command for common project layouts, or "" when nothing obvious exists."""
    for mk in ("Makefile", "makefile", "GNUmakefile"):
        f = worktree / mk
        if f.exists() and re.search(r"^test\s*:", f.read_text(encoding="utf-8", errors="replace"), re.M):
            return "make test"
    if (worktree / "go.mod").exists():
        return "go test ./..."
    pkg = worktree / "package.json"
    if pkg.exists():
        try:
            if (json.loads(pkg.read_text(encoding="utf-8")).get("scripts") or {}).get("test"):
                return "npm test"
        except ValueError:
            pass
    if (worktree / "Cargo.toml").exists():
        return "cargo test --offline"
    return ""


def run_check(worktree, command, cfg):
    """Runs the check IN THE SANDBOX (the code is agent-written). Returns {"command", "code", "output"}."""
    if not command:
        return {"command": "", "code": 0, "output": "no check configured", "skipped": True}
    quiet = lambda *_: None
    code, out = runner.exec_in_sandbox(worktree, ["sh", "-c", command], cfg, log=quiet, err=quiet)
    return {"command": command, "code": code, "output": out[-6000:]}


# --- one attempt ---------------------------------------------------------------------------------------------------

def commits_since(main_repo, base_sha, branch) -> int:
    out = gitinfo.git("rev-list", "--count", f"{base_sha}..{branch}", cwd=main_repo, check=False)
    return int(out) if out.isdigit() else 0


def attempt(st, cfg, model, prompt, log_file: Path, backend=""):
    """Runs `kapsul run` as a child process (own signals, own slot) and records the attempt."""
    result_file = log_file.with_suffix(".result.json")
    cmd = [sys.executable, "-m", "kapsul", "run", "-", "--id", st["task"]["id"], "--model", model,
           "--max-turns", str(cfg.task_turns), "--result-file", str(result_file)]
    if backend:
        cmd += ["--backend", backend]
    if st.get("worktree") and Path(st["worktree"]).exists():
        cmd += ["--worktree", st["worktree"]]
    else:
        cmd += ["--repo", st["main_repo"], "--base", st["base_sha"]]
    with log_file.open("w", encoding="utf-8") as log:
        r = subprocess.run(cmd, input=prompt, text=True, encoding="utf-8", stdout=log, stderr=subprocess.STDOUT)
    try:
        rep = json.loads(result_file.read_text(encoding="utf-8"))
        result_file.unlink()
    except (OSError, ValueError):
        rep = {}
    if rep.get("worktree"):
        st["worktree"], st["branch"] = rep["worktree"], rep["branch"]
    a = {"model": model, "exit_code": r.returncode, "counted": rep.get("counted", 0), "turns": rep.get("turns"),
         "result": (rep.get("result") or "")[-4000:], "log": str(log_file),
         "time": datetime.datetime.now().isoformat(timespec="seconds")}
    st.setdefault("attempts", []).append(a)
    return a


def work(st, cfg, feedback="", say=print, backend=""):
    """Drives one task to a final state: attempt -> check -> retry with the failure -> escalate."""
    main_repo = Path(st["main_repo"])
    logs = state_dir(main_repo)
    logs.mkdir(parents=True, exist_ok=True)
    task = task_of(st)
    models = [st["model"]] * (1 + cfg.retries)
    if cfg.escalate_model and cfg.escalate_model != st["model"]:
        models.append(cfg.escalate_model)
    check_out = ""
    for n, model in enumerate(models):
        k = len(st.get("attempts", [])) + 1
        say(f"[{task.id}] attempt {k} with {model} ...")
        a = attempt(st, cfg, model, tasks_mod.prompt(task, feedback if n == 0 else "", check_out),
                    logs / f"{task.id}.attempt{k}.log", backend)
        if a["exit_code"] == 5:
            st["status"] = "security"
            return say(f"[{task.id}] SECURITY: git metadata changed, see {a['log']}")
        if a["exit_code"] in (2, 3) and not st.get("worktree"):
            st["status"] = "pending"
            return say(f"[{task.id}] not started (exit {a['exit_code']}), see {a['log']}")
        made = commits_since(main_repo, st["base_sha"], st.get("branch") or f"kapsul/{task.id}")
        st["commits"] = made
        if made == 0 and a["exit_code"] == 0:
            st["status"] = "no-changes"
            return say(f"[{task.id}] no changes; the agent explained why (kapsul review show {task.id})")
        if made == 0:
            check_out = "The agent stopped with an error before committing anything:\n" + a["result"][-2000:]
            continue
        command = cfg.check_command or detect_check(Path(st["worktree"]))
        chk = run_check(st["worktree"], command, cfg)
        a["check"] = chk
        if chk["code"] == 0:
            st["status"] = "ready"
            return say(f"[{task.id}] ready for review ({made} commit(s), check: {chk['command'] or 'none'})")
        check_out = f"$ {chk['command']}\n{chk['output']}"
        say(f"[{task.id}] check failed (exit {chk['code']})")
    st["status"] = "failed"
    say(f"[{task.id}] failed after {len(models)} attempt(s); handed over for review")


# --- queue ---------------------------------------------------------------------------------------------------------

def new_state(task, model, main_repo, base_ref, base_sha):
    return {"task": task.as_dict(), "model": model, "status": "pending", "main_repo": str(main_repo),
            "base_ref": base_ref, "base_sha": base_sha, "attempts": []}


def enqueue(plan, main_repo, base_ref, redo=(), say=print):
    """States for the planned tasks; skips tasks already handled unless their id is in `redo`."""
    base_sha = gitinfo.git("rev-parse", base_ref, cwd=main_repo)
    if base_ref == "HEAD":   # remember the branch name: draft PRs are opened against it
        base_ref = gitinfo.git("rev-parse", "--abbrev-ref", "HEAD", cwd=main_repo)
    todo = []
    for task, model, _prio in plan:
        st = load_state(main_repo, task.id)
        if st and st["status"] != "pending" and task.id not in redo:
            continue
        if st and task.id in redo:
            if st["status"] == "pr":
                say(f"[{task.id}] has an open PR; use `kapsul review reject {task.id} -m ...` instead of --redo")
                continue
            # --redo starts over from the base: an agent on the old branch only finds the work already done
            if st.get("worktree"):
                gitinfo.git("worktree", "remove", "--force", st["worktree"], cwd=main_repo, check=False)
            if st.get("branch"):
                gitinfo.git("branch", "-D", st["branch"], cwd=main_repo, check=False)
        st = new_state(task, model, main_repo, base_ref, base_sha)
        if tasks_mod.is_claude(model):
            st["status"] = "claude"
            save_state(main_repo, st)
            say(f"[{task.id}] routed to Claude: {task.title}")
            continue
        save_state(main_repo, st)
        todo.append(st)
    return todo


def run(todo, cfg, say=print, backend=""):
    def one(st):
        try:
            work(st, cfg, say=say, backend=backend)
        except Exception as e:   # keep the queue going; the error is recorded on the task
            st["status"] = "failed"
            st["error"] = str(e)
            say(f"[{st['task']['id']}] error: {e}")
        finally:
            with LOCK:
                save_state(Path(st["main_repo"]), st)

    workers = max(1, cfg.max_concurrent or 1)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, todo))
