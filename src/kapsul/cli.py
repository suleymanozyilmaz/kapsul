"""kapsul command line."""
import argparse
import getpass
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

from kapsul import __version__, claude, config as config_mod, evren, gitinfo, paths, quota, runner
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
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(config_mod.dump(cfg), encoding="utf-8")
    if token:
        config_mod.write_private(paths.credentials_file(), f"EVREN_API_KEY={token}\n")
    _out(f"kapsul: configuration written to {path}")
    if token:
        _out(f"kapsul: token stored in {paths.credentials_file()} (readable only by you)")
    _out("kapsul: next: `kapsul doctor`, then `kapsul run task.md` inside a git repository")
    return 0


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
    if args.model:
        cfg.model = args.model
    task = read_task(args)
    if not task.strip():
        raise runner.JobError("the task is empty")
    job = runner.Job(task=task, job_id=args.id or "", worktree=args.worktree or "", repo=args.repo, base=args.base,
                     max_turns=args.max_turns or 0, backend=args.backend or "", profiles=tuple(args.profile or ()),
                     unsafe=args.unsafe_no_sandbox)
    return runner.run(job, cfg, log=_out)


# --- usage ---------------------------------------------------------------------------------------------------------

def cmd_usage(args):
    cfg = config_mod.load()
    day = quota.quota_day(cfg.quota_reset)
    used = quota.used_on(day)
    limit = f"{cfg.daily_quota:,}" if cfg.daily_quota else "unlimited"
    print(f"Quota day {day} (resets at {cfg.quota_reset}): {used:,} / {limit} tokens counted")
    if cfg.daily_quota:
        print(f"  {used / cfg.daily_quota:.1%} used" + (
            f"; local cutoff at {cfg.quota_threshold:.0%}" if cfg.quota_threshold else "; no local cutoff"))
    jobs = quota.jobs_on(day)
    if jobs:
        print(f"\n{'time':19}  {'job':24} {'counted':>10} {'cache read':>12} {'turns':>5}")
        for r in jobs:
            print(f"{str(r.get('time', ''))[:19]:19}  {str(r.get('job', ''))[:24]:24} {int(r.get('counted') or 0):>10,} "
                  f"{int(r.get('cache_read_tokens') or 0):>12,} {str(r.get('turns') or '-'):>5}"
                  + ("  error" if r.get("error") else ""))
    running = quota.Slot(cfg.max_concurrent, "").holders()
    if running:
        print("\nrunning: " + ", ".join(h.get("job", "?") for h in running))
    print(f"\nlog: {paths.usage_log()}  (approximate; the gateway's own counter is authoritative)")
    return 0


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
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("models", help="list the models available on the Evren gateway")
    p.set_defaults(func=cmd_models)

    p = sub.add_parser("usage", help="token usage against the daily quota")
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
    except (config_mod.ConfigError, BackendUnavailable, gitinfo.GitError, ValueError) as e:
        _out(f"kapsul: {e}")
        return 2
    except RuntimeError as e:
        _out(f"kapsul: {e}")
        return 1
    except KeyboardInterrupt:
        return 130
