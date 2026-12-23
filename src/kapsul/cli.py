"""kapsul command line."""
import argparse
import getpass
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import json

from kapsul import __version__, claude, config as config_mod, evren, gitinfo, paths, quota, review, runner
from kapsul import tasks as tasks_mod, workqueue
from kapsul.sandbox import BackendUnavailable, choose, engine_running, macos_available

EPILOG = """examples:
  kapsul init                              set up the Evren endpoint and token (once)
  kapsul run task.md                       run task.md in a new worktree of the current repo
  kapsul run -m "Fix the failing test in parser_test.go"
  kapsul run task.md --worktree ../repo-fix --max-turns 30
  kapsul models                            models available on the gateway (* = default)
  kapsul run task.md --model NAME          use another model for one job
  kapsul usage                             today's token usage against the daily quota
  kapsul doctor                            check that everything is in place

backlog (delegate to Evren, review with Claude):
  kapsul tasks github                      plan the open issues: priority and routed model
  kapsul queue tasks.md                    delegate, check in the sandbox, retry
  kapsul review list | show ID | approve ID | reject ID -m "..."
  kapsul skill install                     /kapsul skill for Claude Code
"""


def _out(msg=""):
    print(msg, file=sys.stderr)


# --- init ----------------------------------------------------------------------------------------------------------

def cmd_init(args):
    path = paths.config_file()
    try:
        cfg = config_mod.load()
    except config_mod.ConfigError:
        cfg = config_mod.Config()
    endpoint = args.endpoint or cfg.endpoint or config_mod.DEFAULT_ENDPOINT
    if not endpoint:
        _out("kapsul: an endpoint is required")
        return 2
    try:
        cfg.endpoint = config_mod.normalize_endpoint(endpoint)
    except config_mod.ConfigError as e:
        _out(f"kapsul: {e}")
        return 2
    if args.model:
        cfg.model = args.model
    if args.ca_file:
        cfg.ca_file = str(Path(args.ca_file).expanduser().resolve())
    env_token = config_mod.load_token(env={k: v for k, v in os.environ.items() if k in ("EVREN_API_KEY", "EVREN_API")},
                                      credentials=False)
    if args.token_stdin:
        token = sys.stdin.readline().strip()
    elif paths.credentials_file().exists() and config_mod.load_token(env={}) and not args.force:
        token = None
        _out("kapsul: keeping the stored token (use --force to replace it)")
    elif env_token:
        token = env_token
        _out("kapsul: using the token from EVREN_API_KEY")
    else:
        token = getpass.getpass("Evren API token (input hidden): ").strip()
    if token is not None and not token:
        _out("kapsul: a token is required")
        return 2
    if not args.model and sys.stdin.isatty() and not args.token_stdin:
        cfg.model = choose_model(cfg, token or config_mod.load_token())
    if args.daily_quota is not None:
        cfg.daily_quota = args.daily_quota
    else:
        live = None
        if token or config_mod.load_token():
            try:
                live = evren.get_quota(cfg.base_url, token or config_mod.load_token(), cfg.ca_file, timeout=8)
            except evren.GatewayError:
                pass
        if live:
            cfg.daily_quota = live["daily_limit"]
            _out(f"kapsul: daily limit from the Evren platform: {cfg.daily_quota:,} tokens "
                 f"({live['daily_remaining'] or 0:,} left today)")
        elif sys.stdin.isatty() and not args.token_stdin:
            cfg.daily_quota = ask_quota(cfg.daily_quota)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(config_mod.dump(cfg), encoding="utf-8")
    if token:
        config_mod.write_private(paths.credentials_file(), f"EVREN_API_KEY={token}\n")
    _out(f"kapsul: configuration written to {path}")
    if token:
        _out(f"kapsul: token stored in {paths.credentials_file()} (readable only by you)")
    _out("kapsul: next: `kapsul doctor`, then `kapsul run task.md` inside a git repository")
    return 0


def ask_quota(current: int) -> int:
    """The daily limit differs per account and changes over time: ask for the one the platform shows."""
    shown = f"{current:,}" if current else "not set"
    while True:
        try:
            answer = input(f"Daily token limit shown on the Evren platform, e.g. 25000000 (Enter keeps {shown}): ")
        except EOFError:     # no input (closed stdin): keep what we have
            return current
        answer = answer.strip().replace(",", "").replace(".", "").replace("_", "")
        if not answer:
            return current
        if answer.isdigit():
            return int(answer)
        _out("kapsul: enter a whole number of tokens")


def choose_model(cfg, token) -> str:
    """Interactive model menu from the gateway's list; falls back to typing a name."""
    try:
        models = evren.list_models(cfg.base_url, token, cfg.ca_file) if token else []
    except evren.GatewayError as e:
        _out(f"kapsul: could not list the gateway's models ({e})")
        models = []
    if models:
        _out("Models available on the Evren gateway:")
        for i, m in enumerate(models, 1):
            _out(f"  {i:2}) {m}" + ("   (current)" if m == cfg.model else ""))
        prompt = f"Model number or name [{cfg.model}]: "
    else:
        prompt = f"Model name [{cfg.model}]: "
    while True:
        try:
            return evren.pick(models, cfg.model, input(prompt))
        except EOFError:
            return cfg.model
        except ValueError as e:
            _out(f"kapsul: {e}")


# --- run -----------------------------------------------------------------------------------------------------------

def read_task(args):
    if args.message:
        return args.message
    if not args.task:
        raise runner.JobError("give a task file, '-' for stdin, or -m \"text\"")
    if args.task == "-":
        return sys.stdin.read()
    p = Path(args.task)
    if not p.is_file():
        raise runner.JobError(f"task file not found: {p}")
    return p.read_text(encoding="utf-8")


def cmd_run(args):
    cfg = config_mod.load()
    task = read_task(args)
    if not task.strip():
        raise runner.JobError("the task is empty")
    job = runner.Job(task=task, job_id=args.id or "", worktree=args.worktree or "", repo=args.repo, base=args.base,
                     max_turns=args.max_turns or 0, backend=args.backend or "", profiles=tuple(args.profile or ()),
                     unsafe=args.unsafe_no_sandbox, model=args.model or "")
    report = {}
    try:
        return runner.run(job, cfg, log=_out, report=report)
    finally:
        if args.result_file:
            Path(args.result_file).write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")


# --- tasks / queue / review ----------------------------------------------------------------------------------------

def _main_repo(path):
    try:
        return gitinfo.layout(path).main_repo
    except gitinfo.NoCommitsError as e:
        raise runner.JobError(str(e))
    except gitinfo.GitError:
        raise runner.JobError(f"{Path(path).resolve()} is not a git repository")


def _ids(value):
    return {x.strip() for x in (value or "").split(",") if x.strip()}


def _plan(args, cfg, main_repo):
    items = tasks_mod.load(args.source, cwd=main_repo, labels=args.label or (), limit=args.limit)
    plan = tasks_mod.plan(items, cfg)
    only = _ids(getattr(args, "only", ""))
    return [row for row in plan if not only or row[0].id in only]


def cmd_tasks(args):
    cfg = config_mod.load()
    main_repo = _main_repo(args.repo)
    plan = _plan(args, cfg, main_repo)
    if not plan:
        print("no tasks")
        return 0
    w = max(4, *(len(t.id) for t, _, _ in plan))
    print(f"{'id':{w}} {'prio':8} {'model':24} {'status':11} title")
    for t, model, rank in plan:
        st = workqueue.load_state(main_repo, t.id)
        print(f"{t.id:{w}} {tasks_mod.priority_name(rank, cfg):8} {model[:24]:24} "
              f"{(st or {}).get('status', '-'):11} {t.title[:70]}")
    delegated = sum(1 for _, m, _ in plan if not tasks_mod.is_claude(m))
    print(f"\n{delegated} to Evren, {len(plan) - delegated} for Claude. Run: kapsul queue {args.source}")
    return 0


def cmd_queue(args):
    cfg = config_mod.load()
    if args.check is not None:
        cfg.check_command = args.check
    main_repo = _main_repo(args.repo)
    plan = _plan(args, cfg, main_repo)
    if args.dry_run:
        return cmd_tasks(args)
    todo = workqueue.enqueue(plan, main_repo, args.base, redo=_ids(args.redo), say=_out)
    if not todo:
        _out("kapsul: nothing to delegate (see `kapsul review list`; use --redo ID to run a task again)")
        return 0
    _out(f"kapsul: delegating {len(todo)} task(s), {cfg.max_concurrent or 1} at a time")
    workqueue.run(todo, cfg, say=_out, backend=args.backend or "")
    return cmd_review_list(args)


def cmd_review_list(args):
    main_repo = _main_repo(args.repo)
    states = workqueue.all_states(main_repo)
    show_all = getattr(args, "all", False)
    shown = [s for s in states if show_all or s["status"] in workqueue.OPEN]
    if not shown:
        print("no open tasks" + ("" if show_all else " (--all shows closed ones)"))
        return 0
    w = max(4, *(len(s["task"]["id"]) for s in shown))
    print(f"{'id':{w}} {'status':11} {'model':22} {'tries':5} {'tokens':>8}  title")
    for s in shown:
        tokens = sum(int(a.get("counted") or 0) for a in s.get("attempts") or [])
        print(f"{s['task']['id']:{w}} {s['status']:11} {s['model'][:22]:22} {len(s.get('attempts') or []):5} "
              f"{tokens:>8,}  {s['task']['title'][:60]}" + (f"  {s['pr']}" if s.get("pr") else ""))
    return 0


def cmd_review(args):
    if args.action == "list":
        return cmd_review_list(args)
    if not args.id:
        raise runner.JobError(f"kapsul review {args.action} needs a task id")
    main_repo = _main_repo(args.repo)
    st = review.get(main_repo, args.id)
    if args.action == "show":
        print(review.pack(st))
    elif args.action == "approve":
        url = review.approve(st, open_pr=not args.no_pr, remote=args.remote)
        _out(f"kapsul: {args.id} approved" + (f": draft PR {url}" if url else " (no PR opened)"))
    elif args.action == "reject":
        cfg = config_mod.load()
        review.reject(st, args.message or "", cfg, model=args.model or "", say=_out, backend=args.backend or "")
        _out(f"kapsul: {args.id} is now '{st['status']}'")
    elif args.action in ("done", "drop"):
        review.close(st, "done" if args.action == "done" else "dropped", clean=args.clean)
        _out(f"kapsul: {args.id} closed ({st['status']})")
    return 0


def cmd_skill(args):
    target = (Path(args.repo).resolve() / ".claude" if args.project else Path.home() / ".claude") / "skills" / "kapsul"
    target.mkdir(parents=True, exist_ok=True)
    src = Path(__file__).resolve().parent / "data" / "SKILL.md"
    (target / "SKILL.md").write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    _out(f"kapsul: Claude Code skill installed at {target / 'SKILL.md'}; use /kapsul in Claude Code")
    return 0


# --- usage ---------------------------------------------------------------------------------------------------------

def cmd_usage(args):
    cfg = config_mod.load()
    day = quota.quota_day(cfg.quota_reset)
    used = quota.used_on(day)
    token = None if args.offline else config_mod.load_token()
    if token:
        try:
            q = evren.get_quota(cfg.base_url, token, cfg.ca_file, timeout=8)
        except evren.GatewayError as e:
            print(f"Evren platform: quota not available ({e}); showing kapsul's own log\n")
        else:
            print("Evren platform (live):")
            for line in evren.describe_quota(q):
                print(f"  {line}")
            print(f"\nkapsul's own log, quota day {day}: {used:,} tokens counted")
            _print_jobs(day)
            return 0
    if cfg.daily_quota:
        print(f"Quota day {day} (resets at {cfg.quota_reset}): {used:,} / {cfg.daily_quota:,} tokens counted")
    else:
        print(f"Quota day {day} (resets at {cfg.quota_reset}): {used:,} tokens counted")
        print("  daily limit not set: see your limit on the Evren platform, then `kapsul init --daily-quota N`")
    if cfg.daily_quota:
        print(f"  {used / cfg.daily_quota:.1%} used" + (
            f"; local cutoff at {cfg.quota_threshold:.0%}" if cfg.quota_threshold else "; no local cutoff"))
    _print_jobs(day)
    print(f"\nlog: {paths.usage_log()}  (approximate; the gateway's own counter is authoritative)")
    return 0


def _print_jobs(day):
    jobs = quota.jobs_on(day)
    if jobs:
        print(f"\n{'time':19}  {'job':24} {'counted':>10} {'cache read':>12} {'turns':>5}")
        for r in jobs:
            print(f"{str(r.get('time', ''))[:19]:19}  {str(r.get('job', ''))[:24]:24} {int(r.get('counted') or 0):>10,} "
                  f"{int(r.get('cache_read_tokens') or 0):>12,} {str(r.get('turns') or '-'):>5}"
                  + ("  error" if r.get("error") else ""))
    running = quota.Slot(config_mod.load().max_concurrent, "").holders()
    if running:
        print("\nrunning: " + ", ".join(h.get("job", "?") for h in running))


# --- models --------------------------------------------------------------------------------------------------------

def cmd_models(args):
    cfg = config_mod.load()
    token = config_mod.load_token()
    if not token:
        _out("kapsul: Evren token not found: run `kapsul init` or set EVREN_API_KEY")
        return 2
    try:
        models = evren.list_models(cfg.base_url, token, cfg.ca_file)
    except evren.GatewayError as e:
        _out(f"kapsul: could not list models from {cfg.endpoint}: {e}")
        return 1
    for m in models:
        print(("* " if m == cfg.model else "  ") + m)
    if cfg.model not in models:
        _out(f"kapsul: the configured model {cfg.model!r} is not in the gateway's list")
    _out("kapsul: change the default with `kapsul init`, or per job with `kapsul run --model NAME`")
    return 0


# --- doctor --------------------------------------------------------------------------------------------------------

def cmd_doctor(args):
    ok_all = True

    def line(ok, label, detail=""):
        nonlocal ok_all
        mark = {True: "ok  ", False: "FAIL", None: "--  "}[ok]
        if ok is False:
            ok_all = False
        print(f"  [{mark}] {label}" + (f": {detail}" if detail else ""))

    print(f"kapsul {__version__} (Python {sys.version.split()[0]}, {sys.platform})")
    line(sys.version_info >= (3, 11), "python >= 3.11", sys.version.split()[0])
    git = shutil.which("git")
    line(bool(git), "git", subprocess.run([git, "--version"], capture_output=True, text=True).stdout.strip() if git else "not found")
    try:
        cfg = config_mod.load()
        line(True, "config", str(paths.config_file()) if paths.config_file().exists() else "defaults (run `kapsul init`)")
    except config_mod.ConfigError as e:
        line(False, "config", str(e))
        return 1
    line(bool(cfg.endpoint), "Evren endpoint", cfg.endpoint or "not set (kapsul init)")
    line(bool(config_mod.load_token()), "Evren token", "found" if config_mod.load_token() else "not found (kapsul init)")
    if cfg.ca_file:
        line(Path(cfg.ca_file).expanduser().is_file(), "CA bundle", cfg.ca_file)
    if cfg.endpoint and args.network:
        host, port = cfg.endpoint.rsplit(":", 1)
        try:
            socket.create_connection((host.strip("[]"), int(port)), timeout=5).close()
            line(True, "gateway reachable (TCP)", cfg.endpoint)
        except OSError as e:
            line(False, "gateway reachable (TCP)", str(e))
        if config_mod.load_token():
            try:
                q = evren.get_quota(cfg.base_url, config_mod.load_token(), cfg.ca_file, timeout=8)
                line(True, "token accepted, quota", evren.describe_quota(q)[0])
            except evren.GatewayError as e:
                line(False, "token accepted, quota", str(e))
    print("sandboxes:")
    for engine in ("docker", "podman"):
        ok, why = engine_running(engine)
        line(True if ok else None, engine, why)
    ok, why = macos_available()
    line(True if ok else None, "macos sandbox-exec", why)
    try:
        backend = choose(cfg.backend)
        line(True, "selected backend", backend.name)
        if backend.name in ("docker", "podman"):
            v = backend.image_version(cfg.image)
            line(True if v else None, f"image {cfg.image}",
                 f"built by kapsul {v}" if v else "not built yet (built on first run, or `kapsul image build`)")
    except BackendUnavailable as e:
        line(False, "selected backend", str(e))
    if cfg.backend in ("macos", "none") or sys.platform == "darwin":
        c = shutil.which("claude")
        line(bool(c) or None, "claude on PATH (for the macos backend)", c or "not found")
    print("all good" if ok_all else "some checks failed")
    return 0 if ok_all else 1


# --- image / cleanup -----------------------------------------------------------------------------------------------

def _container_backend(cfg, name):
    backend = choose(name or (cfg.backend if cfg.backend in ("docker", "podman") else "auto"))
    if backend.name not in ("docker", "podman"):
        raise BackendUnavailable("this command needs Docker or Podman")
    return backend


def cmd_image(args):
    cfg = config_mod.load()
    backend = _container_backend(cfg, args.engine)
    backend.build_image(args.tag or cfg.image, claude_version=args.claude_version, pull=args.pull)
    _out(f"kapsul: built {args.tag or cfg.image}")
    return 0


def cmd_cleanup(args):
    cfg = config_mod.load()
    backend = _container_backend(cfg, args.engine)
    containers, networks = backend.cleanup_all()
    _out(f"kapsul: removed {containers} container(s) and {networks} network(s) left by interrupted runs")
    return 0


# --- main ----------------------------------------------------------------------------------------------------------

def parser():
    ap = argparse.ArgumentParser(prog="kapsul", description="Run Claude Code agents through the Evren LLM gateway "
                                 "inside a sandbox.", epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"kapsul {__version__}")
    sub = ap.add_subparsers(dest="cmd", metavar="COMMAND")

    p = sub.add_parser("init", help="configure the Evren endpoint and token")
    p.add_argument("--endpoint", help=f"gateway host or host:port (default {config_mod.DEFAULT_ENDPOINT})")
    p.add_argument("--model", help=f"model, skips the menu (default {config_mod.DEFAULT_MODEL}; see `kapsul models`)")
    p.add_argument("--ca-file", help="corporate CA bundle for the gateway's TLS")
    p.add_argument("--daily-quota", type=int, metavar="N",
                   help="daily token limit (default: read from the platform's /v1/quota, else asked)")
    p.add_argument("--token-stdin", action="store_true", help="read the token from stdin (for scripts)")
    p.add_argument("--force", action="store_true", help="replace an existing token")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("run", help="run an agent task in a sandbox")
    p.add_argument("task", nargs="?", help="task file (the agent's prompt), or '-' for stdin")
    p.add_argument("-m", "--message", help="task text instead of a file")
    p.add_argument("--id", help="job id (default: timestamp); also names the branch kapsul/<id>")
    p.add_argument("--worktree", help="use this existing worktree instead of creating one")
    p.add_argument("--repo", default=".", help="repository to create the worktree from (default: .)")
    p.add_argument("--base", default="HEAD", help="start point of the new branch (default: HEAD)")
    p.add_argument("--max-turns", type=int, help="turn limit (default from config: 60)")
    p.add_argument("--model", help="model for this job (default from config; see `kapsul models`)")
    p.add_argument("--backend", choices=config_mod.BACKENDS, help="sandbox backend (default: auto)")
    p.add_argument("--profile", action="append", choices=sorted(claude.PROFILES),
                   help="tool profile, repeatable (default: detected from project files)")
    p.add_argument("--unsafe-no-sandbox", action="store_true", help="run without any sandbox (not recommended)")
    p.add_argument("--result-file", help=argparse.SUPPRESS)
    p.set_defaults(func=cmd_run)

    def source_args(p):
        p.add_argument("source", help="'github', 'github:owner/repo', or a markdown file/directory of tasks")
        p.add_argument("--label", action="append", help="only tasks with this label (repeatable)")
        p.add_argument("--limit", type=int, default=50, help="at most this many tasks (default 50)")
        p.add_argument("--only", help="comma-separated task ids")
        p.add_argument("--repo", default=".", help="repository (default: .)")

    p = sub.add_parser("tasks", help="list tasks with their priority and routed model")
    source_args(p)
    p.set_defaults(func=cmd_tasks)

    p = sub.add_parser("queue", help="delegate tasks to Evren models, check and retry them")
    source_args(p)
    p.add_argument("--base", default="HEAD", help="start point for the task branches (default: HEAD)")
    p.add_argument("--check", help="test command run in the sandbox after each job (default: detected)")
    p.add_argument("--redo", help="comma-separated task ids to run again")
    p.add_argument("--backend", choices=config_mod.BACKENDS)
    p.add_argument("--dry-run", action="store_true", help="only show the plan")
    p.set_defaults(func=cmd_queue)

    p = sub.add_parser("review", help="review delegated tasks: list, show, approve, reject, done, drop")
    p.add_argument("action", choices=["list", "show", "approve", "reject", "done", "drop"])
    p.add_argument("id", nargs="?")
    p.add_argument("-m", "--message", help="feedback for reject")
    p.add_argument("--model", help="Evren model for reject (default: the task's model)")
    p.add_argument("--no-pr", action="store_true", help="approve without pushing or opening a PR")
    p.add_argument("--remote", default="origin", help="remote to push to (default: origin)")
    p.add_argument("--clean", action="store_true", help="done/drop: also remove the worktree and branch")
    p.add_argument("--all", action="store_true", help="list: include closed tasks")
    p.add_argument("--backend", choices=config_mod.BACKENDS)
    p.add_argument("--repo", default=".", help="repository (default: .)")
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("skill", help="install the /kapsul skill for Claude Code")
    p.add_argument("action", choices=["install"])
    p.add_argument("--project", action="store_true", help="into this repo's .claude/ instead of ~/.claude/")
    p.add_argument("--repo", default=".")
    p.set_defaults(func=cmd_skill)

    p = sub.add_parser("models", help="list the models available on the Evren gateway")
    p.set_defaults(func=cmd_models)

    p = sub.add_parser("usage", help="live quota from the Evren platform, plus kapsul's own job log")
    p.add_argument("--offline", action="store_true", help="do not ask the platform; local log only")
    p.set_defaults(func=cmd_usage)

    p = sub.add_parser("doctor", help="check the installation")
    p.add_argument("--network", action="store_true", help="also test a TCP connection to the gateway")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("image", help="build the agent container image")
    p.add_argument("action", choices=["build"])
    p.add_argument("--engine", choices=["docker", "podman"])
    p.add_argument("--tag", help="image tag (default from config: kapsul-agent:latest)")
    p.add_argument("--claude-version", default="latest", help="Claude Code npm version to install")
    p.add_argument("--pull", action="store_true", help="pull a newer base image")
    p.set_defaults(func=cmd_image)

    p = sub.add_parser("cleanup", help="remove containers/networks left by interrupted runs")
    p.add_argument("--engine", choices=["docker", "podman"])
    p.set_defaults(func=cmd_cleanup)
    return ap


def main(argv=None):
    ap = parser()
    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        return 2
    try:
        return args.func(args)
    except runner.JobError as e:
        _out(f"kapsul: {e}")
        return e.code
    except (config_mod.ConfigError, BackendUnavailable, gitinfo.GitError, tasks_mod.TaskError, review.ReviewError,
            ValueError) as e:
        _out(f"kapsul: {e}")
        return 2
    except RuntimeError as e:
        _out(f"kapsul: {e}")
        return 1
    except KeyboardInterrupt:
        return 130
