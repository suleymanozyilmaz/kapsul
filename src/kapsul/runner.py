"""One agent job, end to end: checks, worktree, quota, sandboxed Claude Code run, integrity check, usage log."""
import datetime
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from kapsul import claude, config as config_mod, gitinfo, paths, quota, evren
from kapsul.sandbox import RunSpec, choose, process

JOB_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class JobError(Exception):
    def __init__(self, message, code=2):
        super().__init__(message)
        self.code = code


@dataclass
class Job:
    task: str
    job_id: str = ""
    worktree: str = ""          # existing worktree to use; empty = create one from the repo at `repo`
    repo: str = "."
    base: str = "HEAD"
    max_turns: int = 0
    backend: str = ""
    profiles: tuple = ()
    unsafe: bool = False
    model: str = ""             # overrides cfg.model for this job


def new_job_id():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def prepare_worktree(job: Job, cfg) -> gitinfo.Layout:
    if job.worktree:
        return gitinfo.layout(job.worktree)
    try:
        repo = gitinfo.layout(job.repo)
    except gitinfo.NoCommitsError as e:
        raise JobError(str(e))
    except gitinfo.GitError:
        raise JobError(f"{Path(job.repo).resolve()} is not a git repository; run kapsul inside one or pass --worktree")
    root = Path(cfg.worktree_root).expanduser() if cfg.worktree_root else \
        repo.main_repo.parent / f"{repo.main_repo.name}.kapsul"
    path = root / job.job_id
    if path.exists():
        raise JobError(f"worktree already exists: {path} (choose another --id or pass --worktree {path})")
    return gitinfo.add_worktree(repo.main_repo, path, f"kapsul/{job.job_id}", job.base)


FALLBACK_IDENTITY = ("kapsul agent", "kapsul@localhost")


def git_identity(lay: gitinfo.Layout):
    """Author/committer for the agent's commits: the operator's git identity for this repository, read outside
    the sandbox (the container sees no ~/.gitconfig), or a neutral fallback."""
    name = gitinfo.git("config", "user.name", cwd=lay.worktree, check=False)
    email = gitinfo.git("config", "user.email", cwd=lay.worktree, check=False)
    if not (name and email):
        name, email = FALLBACK_IDENTITY
    return {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email}


def check_layout(lay: gitinfo.Layout, cfg):
    if lay.branch == "HEAD":
        raise JobError("the working tree is on a detached HEAD; the agent needs its own branch")
    if lay.branch in cfg.protected_branches:
        raise JobError(f"refusing to run on protected branch '{lay.branch}'; use a separate branch/worktree "
                       f"(kapsul creates one for you when --worktree is not given)")
    for p in (lay.worktree, lay.common):
        if "," in str(p):
            raise JobError(f"paths containing ',' are not supported: {p}")


def common_checks(cfg):
    if not cfg.endpoint:
        raise JobError("Evren endpoint is not configured: run `kapsul init` or set EVREN_ENDPOINT")
    ca = Path(cfg.ca_file).expanduser().resolve() if cfg.ca_file else None
    if ca and not ca.is_file():
        raise JobError(f"ca_file not found: {ca}")
    return ca


def pick_backend(name, unsafe, err):
    backend = choose("none") if unsafe else choose(name)
    if backend.name == "none" and not unsafe:
        raise JobError("backend 'none' runs without a sandbox; pass --unsafe-no-sandbox to confirm")
    if backend.name == "none":
        err("kapsul: WARNING: running WITHOUT a sandbox. The agent has your full user rights, network and files.")
    return backend


def run(job: Job, cfg, log=print, err=lambda m: print(m, file=sys.stderr), report=None) -> int:
    """Runs one job. If `report` (a dict) is given, it is filled with a machine-readable summary."""
    report = {} if report is None else report
    model = job.model or cfg.model
    job.job_id = job.job_id or new_job_id()
    if not JOB_RE.fullmatch(job.job_id):
        raise JobError(f"invalid job id (letters, digits, '.', '_', '-'; max 64): {job.job_id}")
    ca = common_checks(cfg)
    token = config_mod.load_token()
    if not token:
        raise JobError("Evren token not found: run `kapsul init` or set EVREN_API_KEY")

    day = quota.quota_day(cfg.quota_reset)
    used = quota.used_on(day)
    if cfg.quota_threshold:
        live = None
        try:   # the platform's counter is authoritative; kapsul's own log is the fallback
            live = evren.get_quota(cfg.base_url, token, cfg.ca_file, timeout=8)
        except evren.GatewayError:
            pass
        if live and live["daily_used"] is not None:
            if quota.over_threshold(live["daily_used"], live["daily_limit"], cfg.quota_threshold):
                raise JobError(f"quota threshold reached on the Evren platform ({live['daily_used']:,} / "
                               f"{live['daily_limit']:,} tokens today); job not started", 3)
        elif quota.over_threshold(used, cfg.daily_quota, cfg.quota_threshold):
            raise JobError(f"local quota threshold reached ({used:,} / {cfg.daily_quota:,} tokens today); "
                           "job not started", 3)

    backend = pick_backend(job.backend or cfg.backend, job.unsafe, err)

    lay = prepare_worktree(job, cfg)
    check_layout(lay, cfg)
    profiles = claude.resolve_profiles(lay.worktree, job.profiles or cfg.profiles)
    turns = job.max_turns or cfg.max_turns

    slot = quota.Slot(cfg.max_concurrent, job.job_id)
    if not slot.try_acquire():
        holders = ", ".join(h.get("job", "?") for h in slot.holders())
        raise JobError(f"{cfg.max_concurrent} Evren jobs already running ({holders}); the gateway allows about "
                       f"{cfg.max_concurrent} concurrent requests. Try again later.", 3)

    report.update({"job": job.job_id, "worktree": str(lay.worktree), "branch": lay.branch,
                   "main_repo": str(lay.main_repo), "model": model, "backend": backend.name})
    env = claude.environment(cfg.base_url, model)
    env.update(claude.profile_env(profiles, lay.worktree))
    env.update(git_identity(lay))
    spec = RunSpec(job=job.job_id, layout=lay,
                   command=claude.command(turns, profiles, cfg.extra_allowed_tools, cfg.extra_disallowed_tools),
                   env=env, secret_env={"ANTHROPIC_AUTH_TOKEN": token}, endpoint=cfg.endpoint,
                   task=job.task.encode("utf-8"), ca_file=ca, image=cfg.image, memory=cfg.memory, cpus=cfg.cpus)

    log(f"kapsul: job {job.job_id} | backend {backend.name} | model {model} | profiles "
        f"{', '.join(profiles) or '-'} | max turns {turns}")
    log(f"kapsul: worktree {lay.worktree} (branch {lay.branch})")
    (lay.common / "hooks").mkdir(exist_ok=True)   # exists before the snapshot; sandboxes keep it read-only
    before = gitinfo.snapshot(lay)
    interrupted = None
    try:
        with slot:
            try:
                result = backend.run(spec, log=log)
            except process.Interrupted as e:
                interrupted = e
                result = None
    finally:
        code = integrity_check(lay, before, err)
        report["integrity"] = code

    if interrupted:
        err(f"kapsul: job {job.job_id} interrupted")
        return interrupted.exit_code
    data = claude.parse_result(result.stdout)
    if data is None:
        err(f"kapsul: Claude Code returned no JSON result (exit code {result.returncode})")
        tail = (result.stderr or result.stdout).strip().splitlines()[-20:]
        if tail:
            err("\n".join(tail))
        report.update({"exit_code": result.returncode or 1, "error": True, "result": "\n".join(tail)})
        return result.returncode or 1
    usage = quota.usage_from_result(data)
    counted = usage["input_tokens"] + usage["output_tokens"]
    quota.record({"day": day, "time": datetime.datetime.now().isoformat(timespec="seconds"), "job": job.job_id,
                  "model": model, "backend": backend.name, **usage, "counted": counted,
                  "turns": data.get("num_turns"), "error": bool(data.get("is_error")),
                  "duration_ms": data.get("duration_ms"), "worktree": str(lay.worktree)})
    print(data.get("result") or "", flush=True)
    denials = data.get("permission_denials") or []
    log(f"\nkapsul: {counted:,} tokens counted (input {usage['input_tokens']:,} + output {usage['output_tokens']:,}; "
        f"cache read {usage['cache_read_tokens']:,}) in {data.get('num_turns')} turns; today "
        f"{used + counted:,}" + (f" / {cfg.daily_quota:,}" if cfg.daily_quota else "") + (f"; {len(denials)} tool calls denied" if denials else "")
        + (" | ERROR" if data.get("is_error") else ""))
    log(f"kapsul: review:  git -C \"{lay.main_repo}\" log -p HEAD..{lay.branch}")
    exit_code = code or (1 if data.get("is_error") else 0)
    report.update({"exit_code": exit_code, "error": bool(data.get("is_error")), "result": data.get("result") or "",
                   "counted": counted, "turns": data.get("num_turns"), "denied": len(denials)})
    return exit_code


def exec_in_sandbox(worktree, argv, cfg, log=print, err=lambda m: print(m, file=sys.stderr), timeout_note=""):
    """Runs a plain command (e.g. the project's tests) in the sandbox for an existing worktree: no model, no
    token. Agent-written code must never run outside the sandbox. Returns (exit code, combined output)."""
    ca = common_checks(cfg)
    backend = pick_backend(cfg.backend, False, err)
    lay = gitinfo.layout(worktree)
    check_layout(lay, cfg)
    profiles = claude.resolve_profiles(lay.worktree, cfg.profiles)
    env = {"GIT_TERMINAL_PROMPT": "0", **claude.profile_env(profiles, lay.worktree), **git_identity(lay)}
    spec = RunSpec(job="exec", layout=lay, command=list(argv), env=env, secret_env={}, endpoint=cfg.endpoint,
                   task=b"", ca_file=ca, image=cfg.image, memory=cfg.memory, cpus=cfg.cpus)
    (lay.common / "hooks").mkdir(exist_ok=True)
    before = gitinfo.snapshot(lay)
    try:
        result = backend.run(spec, log=log)
    finally:
        integrity = integrity_check(lay, before, err)
    return (integrity or result.returncode), (result.stdout + result.stderr)


def integrity_check(lay, before, err) -> int:
    """Git metadata must be unchanged and no other branch may have moved. Returns 0 or 5."""
    try:
        after = gitinfo.snapshot(lay)
    except gitinfo.GitError as e:
        err(f"kapsul: WARNING: could not verify git metadata after the run: {e}")
        return 5
    changed, moved = gitinfo.compare(lay, before, after)
    if moved:
        gitinfo.restore_refs(lay, moved)
        err("kapsul: WARNING: the agent moved other refs; they were restored: " + ", ".join(sorted(moved)))
    if changed:
        err("kapsul: SECURITY WARNING: git metadata changed during the run. Do NOT run git in this worktree before "
            "inspecting these paths:\n  " + "\n  ".join(changed))
    return 5 if changed or moved else 0
