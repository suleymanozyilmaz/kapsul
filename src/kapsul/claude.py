"""Builds the Claude Code command line and environment for a sandboxed, non-interactive (`claude -p`) run.

The tool allow/deny lists are the *second* line of defence. The first is the OS sandbox (container or
sandbox-exec): commands in the allow list (`make`, `npm run`, test runners) run arbitrary project code, so the
lists alone could never stop secret reads or network access.
"""
import json
from pathlib import Path

BASE_TOOLS = [
    "Read", "Edit", "Write", "Glob", "Grep",
    "Bash(ls:*)", "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git show:*)",
    "Bash(git add:*)", "Bash(git commit:*)", "Bash(git rev-parse:*)",
]

PROFILES = {
    "go": {
        "detect": ["go.mod"],
        "tools": ["Bash(go build:*)", "Bash(go test:*)", "Bash(go vet:*)", "Bash(go fmt:*)", "Bash(gofmt:*)",
                  "Bash(go mod tidy:*)", "Bash(go mod vendor:*)", "Bash(go version)"],
        # No network in the sandbox: never try to download modules or toolchains.
        "env": {"GOPROXY": "off", "GOTOOLCHAIN": "local"},
    },
    "node": {
        "detect": ["package.json"],
        "tools": ["Bash(npm test:*)", "Bash(npm run:*)", "Bash(node --version)", "Bash(npx tsc:*)"],
        "env": {"npm_config_offline": "true"},
    },
    "python": {
        "detect": ["pyproject.toml", "setup.py", "setup.cfg", "requirements.txt"],
        "tools": ["Bash(python3 -m unittest:*)", "Bash(python3 -m pytest:*)", "Bash(pytest:*)",
                  "Bash(python3 -m compileall:*)"],
        "env": {"PIP_NO_INDEX": "1", "PYTHONDONTWRITEBYTECODE": "1"},
    },
    "rust": {
        "detect": ["Cargo.toml"],
        "tools": ["Bash(cargo build:*)", "Bash(cargo test:*)", "Bash(cargo check:*)", "Bash(cargo fmt:*)",
                  "Bash(cargo clippy:*)"],
        "env": {"CARGO_NET_OFFLINE": "true"},
    },
    "make": {
        "detect": ["Makefile", "makefile", "GNUmakefile"],
        "tools": ["Bash(make:*)"],
        "env": {},
    },
}

DISALLOWED_TOOLS = [
    "WebFetch", "WebSearch", "Agent",
    "Bash(git push:*)", "Bash(git pull:*)", "Bash(git fetch:*)", "Bash(git merge:*)", "Bash(git rebase:*)",
    "Bash(git reset:*)", "Bash(git checkout:*)", "Bash(git switch:*)", "Bash(git branch:*)", "Bash(git remote:*)",
    "Bash(git config:*)", "Bash(git worktree:*)", "Bash(git update-ref:*)",
    "Bash(curl:*)", "Bash(wget:*)", "Bash(ssh:*)", "Bash(scp:*)", "Bash(nc:*)",
    "Bash(go get:*)", "Bash(go install:*)", "Bash(npm install:*)", "Bash(npm i:*)", "Bash(pip install:*)",
    "Bash(cat:*)", "Bash(env)", "Bash(printenv:*)",
    "Read(**/.env)", "Read(**/.env.*)", "Read(**/secrets/**)", "Edit(**/.env)", "Edit(**/.env.*)",
]

# Inline --settings: command-line level, above user/project/local settings files (which live where the agent can
# write). The inner Claude Code Bash sandbox stays off: it cannot nest inside sandbox-exec, and the container
# image has no bubblewrap. Its escape hatch (dangerouslyDisableSandbox) is closed regardless.
SETTINGS = {"sandbox": {"allowUnsandboxedCommands": False, "autoAllowBashIfSandboxed": False}}


def detect_profiles(worktree: Path):
    return [name for name, p in PROFILES.items() if any((worktree / f).exists() for f in p["detect"])]


def resolve_profiles(worktree: Path, configured):
    names = list(configured) or detect_profiles(worktree)
    unknown = [n for n in names if n not in PROFILES]
    if unknown:
        raise ValueError(f"unknown profile(s): {', '.join(unknown)} (known: {', '.join(PROFILES)})")
    return names


def allowed_tools(profiles, extra=()):
    out = list(BASE_TOOLS)
    for name in profiles:
        out += PROFILES[name]["tools"]
    out += list(extra)
    return list(dict.fromkeys(out))


def profile_env(profiles, worktree: Path | None = None):
    env = {}
    for name in profiles:
        env.update(PROFILES[name]["env"])
    if "go" in profiles and worktree is not None and (worktree / "vendor").is_dir():
        env["GOFLAGS"] = "-mod=vendor"
    return env


def command(max_turns: int, profiles, extra_allowed=(), extra_disallowed=()):
    return [
        "claude", "-p", "--output-format", "json", "--max-turns", str(max_turns),
        "--permission-mode", "acceptEdits",
        "--settings", json.dumps(SETTINGS, separators=(",", ":")),
        "--allowedTools", *allowed_tools(profiles, extra_allowed),
        "--disallowedTools", *list(dict.fromkeys(DISALLOWED_TOOLS + list(extra_disallowed))),
    ]


def environment(base_url: str, model: str):
    """Non-secret environment for Claude Code. The token is passed separately as ANTHROPIC_AUTH_TOKEN."""
    return {
        "ANTHROPIC_BASE_URL": base_url,
        "ANTHROPIC_MODEL": model,
        "ANTHROPIC_DEFAULT_OPUS_MODEL": model,
        "ANTHROPIC_DEFAULT_SONNET_MODEL": model,
        "ANTHROPIC_DEFAULT_HAIKU_MODEL": model,
        "CLAUDE_CODE_SUBAGENT_MODEL": model,
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "DISABLE_AUTOUPDATER": "1",
        "GIT_TERMINAL_PROMPT": "0",
    }


def parse_result(stdout: str):
    """The last JSON line of `claude -p --output-format json`, or None."""
    for line in reversed(stdout.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return None
