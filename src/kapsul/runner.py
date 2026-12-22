"""One agent job, end to end: checks, worktree, quota, sandboxed Claude Code run, integrity check, usage log."""
import datetime
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from kapsul import claude, config as config_mod, gitinfo, paths, quota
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


def new_job_id():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def prepare_worktree(job: Job, cfg) -> gitinfo.Layout:
    if job.worktree:
        return gitinfo.layout(job.worktree)
    try:
        repo = gitinfo.layout(job.repo)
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


def run(job: Job, cfg, log=print, err=lambda m: print(m, file=sys.stderr)) -> int:
    job.job_id = job.job_id or new_job_id()
    if not JOB_RE.fullmatch(job.job_id):
        raise JobError(f"invalid job id (letters, digits, '.', '_', '-'; max 64): {job.job_id}")
    if not cfg.endpoint:
        raise JobError("Evren endpoint is not configured: run `kapsul init` or set EVREN_ENDPOINT")
    token = config_mod.load_token()
    if not token:
        raise JobError("Evren token not found: run `kapsul init` or set EVREN_API_KEY")
    ca = Path(cfg.ca_file).expanduser().resolve() if cfg.ca_file else None
    if ca and not ca.is_file():
        raise JobError(f"ca_file not found: {ca}")

    day = quota.quota_day(cfg.quota_reset)
    used = quota.used_on(day)
    if quota.over_threshold(used, cfg.daily_quota, cfg.quota_threshold):
        raise JobError(f"local quota threshold reached ({used:,} / {cfg.daily_quota:,} tokens today); job not started", 3)

    backend = choose(job.backend or cfg.backend) if not job.unsafe else choose("none")
    if backend.name == "none" and not job.unsafe:
        raise JobError("backend 'none' runs without a sandbox; pass --unsafe-no-sandbox to confirm")
    if backend.name == "none":
        err("kapsul: WARNING: running WITHOUT a sandbox. The agent has your full user rights, network and files.")

    lay = prepare_worktree(job, cfg)
    check_layout(lay, cfg)
    profiles = claude.resolve_profiles(lay.worktree, job.profiles or cfg.profiles)
    turns = job.max_turns or cfg.max_turns

    slot = quota.Slot(cfg.max_concurrent, job.job_id)
    if not slot.try_acquire():
        holders = ", ".join(h.get("job", "?") for h in slot.holders())
        raise JobError(f"{cfg.max_concurrent} Evren jobs already running ({holders}); the gateway allows about "
                       f"{cfg.max_concurrent} concurrent requests. Try again later.", 3)

    env = claude.environment(cfg.base_url, cfg.model)
    env.update(claude.profile_env(profiles, lay.worktree))
    env.update(git_identity(lay))
    spec = RunSpec(job=job.job_id, layout=lay,
                   command=claude.command(turns, profiles, cfg.extra_allowed_tools, cfg.extra_disallowed_tools),
                   env=env, secret_env={"ANTHROPIC_AUTH_TOKEN": token}, endpoint=cfg.endpoint,
                   task=job.task.encode("utf-8"), ca_file=ca, image=cfg.image, memory=cfg.memory, cpus=cfg.cpus)

    log(f"kapsul: job {job.job_id} | backend {backend.name} | model {cfg.model} | profiles "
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

    if interrupted:
        err(f"kapsul: job {job.job_id} interrupted")
        return interrupted.exit_code
    data = claude.parse_result(result.stdout)
    if data is None:
        err(f"kapsul: Claude Code returned no JSON result (exit code {result.returncode})")
        tail = (result.stderr or result.stdout).strip().splitlines()[-20:]
        if tail:
            err("\n".join(tail))
        return result.returncode or 1
    usage = quota.usage_from_result(data)
    counted = usage["input_tokens"] + usage["output_tokens"]
    quota.record({"day": day, "time": datetime.datetime.now().isoformat(timespec="seconds"), "job": job.job_id,
                  "model": cfg.model, "backend": backend.name, **usage, "counted": counted,
                  "turns": data.get("num_turns"), "error": bool(data.get("is_error")),
                  "duration_ms": data.get("duration_ms"), "worktree": str(lay.worktree)})
    print(data.get("result") or "", flush=True)
    denials = data.get("permission_denials") or []
    log(f"\nkapsul: {counted:,} tokens counted (input {usage['input_tokens']:,} + output {usage['output_tokens']:,}; "
        f"cache read {usage['cache_read_tokens']:,}) in {data.get('num_turns')} turns; today "
        f"{used + counted:,} / {cfg.daily_quota:,}" + (f"; {len(denials)} tool calls denied" if denials else "")
        + (" | ERROR" if data.get("is_error") else ""))
    log(f"kapsul: review:  git -C \"{lay.main_repo}\" log -p HEAD..{lay.branch}")
    if code:
        return code
    return 1 if data.get("is_error") else 0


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
