<p align="center">
  <img src="docs/assets/hero.en.svg" width="880" alt="kapsul: Planning and review stay with the main model, helper models do the routine coding. All in an isolated sandbox.">
</p>

<p align="center">
  <a href="https://github.com/suleymanozyilmaz/kapsul/actions/workflows/ci.yml"><img src="https://github.com/suleymanozyilmaz/kapsul/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/platform-Linux%20%C2%B7%20macOS%20%C2%B7%20Windows-6E56CF" alt="Linux · macOS · Windows">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-D97757" alt="MIT"></a>
</p>

<p align="center"><a href="README.md">Türkçe</a> · <a href="docs/security.md">Security model</a> · <a href="CONTRIBUTING.md">Contributing</a></p>

> **Unofficial.** kapsul is an independent open-source project, not affiliated with the Evren Platform or its
> operators. It works with **your own Evren LLM API key**; all usage counts against your account and is subject to
> the platform's terms.

## What it is for

When you work with Claude Code, most tokens go to routine work: small bug fixes, simple features, test
updates. kapsul hands that work to models on the [Evren LLM gateway](https://evren.ssyz.org.tr) (for example
`deepseek-v4.1-flash`). Planning, the hard tasks and reviewing results from a short package stay with the main
model (today, Claude).

<p align="center">
  <img src="docs/assets/flow.en.svg" width="900" alt="Flow: 1) The main model (today Claude Code) reads 50 issues and plans. 2) With your approval it delegates tasks by label rules (bug → deepseek, feature → glm) to Evren models, which do and test the work in the sandbox. 3) The main model reviews the review package (task, agent report, test result, diff) and sends rejected work back for one more round with feedback. 4) With your approval it opens a draft PR. security/architecture tasks stay with the main model.">
</p>

Meanwhile the agent runs in a **sandbox**, an isolated environment separated from the rest of your computer: it
writes and tests code in its own copy of the project, but cannot reach your credentials or the rest of the internet.

Two ways to use it:
- **Backlog mode:** delegates GitHub issues or tasks from a markdown file, tests them and prepares them for
  review. With the `/kapsul` skill in Claude Code, the whole process runs from one session.
- **Single job:** `kapsul run -m "fix that test"` runs one task with an Evren model in the sandbox.

## What is the sandbox?

Think of the AI agent writing the code as a guest working on your computer. kapsul does not hand over the house
keys; it gives the guest a closed room containing only what the job needs. Technically, that room is a
Docker/Podman container or macOS's built-in `sandbox-exec` protection.

| The agent can | The agent cannot |
|---|---|
| Read and write files in its own copy of the project | Write to your main checkout or your other files |
| Run the tests and commit to its own branch | Plant a git hook that later runs code with your privileges |
| Talk to the model on the Evren gateway | Reach any other address on the internet |
| | Read secrets such as `.env`, `~/.ssh` or `~/.aws` |

**Why is it needed?** Claude Code's tool allowlist is not a security boundary on its own. Allowed commands (`make`,
`npm run`, `go test`) run the project's code with your privileges. A malicious instruction hidden in an issue or a
file (a prompt injection) could use that to read your `.env` or reach the network. The risk grows when the code was
written by another model. kapsul moves the boundary to the operating system, and it never runs agent-written code
outside the sandbox. Details and known limits are in the [security model](docs/security.md).

```text
kapsul run task.md
  ├─ new branch and worktree:  ../myrepo.kapsul/<job>  (kapsul/<job>)
  ├─ sandbox:  Docker/Podman container  or  macOS sandbox-exec
  │    ├─ network:  only through a filtering proxy → Evren gateway
  │    ├─ writes:   only the worktree + its own branch
  │    └─ hidden:   .env, secrets/, ~/.ssh, ~/.aws ...
  ├─ claude -p  (model: deepseek-v4.1-flash)
  └─ result + usage log + git integrity check
```

## Why not rely on a single model?

Frontier models from providers such as OpenAI, Anthropic and Google are very capable, and they come with safeguards
against misuse. Those safeguards are necessary, but in cybersecurity they can sometimes also stop harmless,
legitimate work: fixing a vulnerability in your own code, writing a security test or analysing a log. Models run
on-premises can be a better fit for this kind of work, because the organisation can set the rules to match its own
needs.

So we think the right approach is not to depend on one model but to **give each task to the model that suits it**.
Today kapsul works with Claude and the Evren Platform; future versions may support other providers and on-premises
models.

- Today you decide which task goes to which model with [`[[routes]]` rules](examples/config.toml).
  The example config leaves `security` tasks to Claude; you can route them to an Evren model instead.
- The Evren gateway has a content filter of its own and may refuse some security-related prompts.
- kapsul does not try to bypass the safeguards of any model or platform. Use it only for legitimate work on systems
  you are authorised to work on.

## Purpose of the project

I write kapsul as an independent open-source developer. The goal is not to exploit the Evren Platform's resources
but to **help more people use it, and use it more**, by bringing it into developers' everyday work.

- **It respects the platform's rules.** Everyone uses their own account and their own key. kapsul reads the quota
  from the platform and shows it, and limits how many jobs run at once; it has no feature for getting around quotas
  or usage limits.
- **It does not compete with AI providers.** Claude is an essential part of the workflow: it does the hard tasks and
  reviews the results. Evren models take on the routine work. The aim is to use them well together, not to replace
  one with the other.

Feedback from the Evren team or from providers is welcome; just open an
[issue](https://github.com/suleymanozyilmaz/kapsul/issues).

## Install

Requirements:
- Python 3.11+ and git
- An Evren account and an LLM API key (from the Evren panel)
- One of these to provide the sandbox:

| System | Sandbox provided by |
|---|---|
| Linux | Docker or Podman |
| Windows | Docker Desktop (WSL 2, Linux containers) or Podman Desktop |
| macOS | Docker Desktop / Podman, or the built-in `sandbox-exec` (nothing to install) |

Optional:
- **[GitHub CLI](https://cli.github.com) (`gh`):** to read issues from GitHub and open draft PRs.
- **Claude Code:** needed on your machine for the `/kapsul` skill and the macOS `sandbox-exec` backend. The
  container image already has it.

```sh
pipx install git+https://github.com/suleymanozyilmaz/kapsul   # or: uv tool install git+https://...
kapsul init                # asks for the API key, offers the model list, reads the daily limit from the platform
kapsul doctor --network    # is everything in place, is the key accepted?
```

The container image (`kapsul-agent`) is built locally on first use. It contains Claude Code, git, python3 and
make. You can build it ahead of time with `kapsul image build`.

## Backlog: delegate to Evren, review with Claude

<p align="center"><img src="docs/assets/terminal.svg" width="760" alt="Example session: output of kapsul tasks github, kapsul queue github and kapsul review approve"></p>

```sh
kapsul tasks github            # plan: each task's priority (from labels) and model (from rules)
kapsul queue github            # delegate → test in the sandbox → retry with the failure → escalate if set
kapsul review list             # states and tokens spent
kapsul review show gh-42       # the compact package Claude reads: task, agent report, test result, diff
kapsul review approve gh-42    # pushes the branch, opens a draft PR (--no-pr: approve only)
kapsul review reject gh-42 -m "Also handle the empty list"     # one more Evren round with feedback
kapsul review done gh-43       # close a task Claude did itself  ·  drop: give up (--clean: delete the branch)
```

- **Sources:** `github` (open issues of the current repo), `github:owner/repo`, or a local markdown file or
  directory. In markdown, every `## ` heading is a task, optionally followed by `labels:` and `id:` lines
  ([example](examples/tasks.md)). Filter with `--label bug`, `--only a,b`, `--limit 20`.
- **Routing:** `[[routes]]` rules in the config; the first rule matching an issue label wins, for example
  `bug` → deepseek, `feature` → glm, `security`/`architecture` → `claude`. Tasks routed to `claude` are not
  delegated: Claude does them in the session. Tasks matching no rule go to the default model.
- **Priority:** from labels `p0` > `critical` > `p1` > `high` > `p2` > `medium` > `p3` > `low`. Tasks run in
  that order, at most `max_concurrent` (default 2) at a time.
- **Pre-check:** the project's tests (`make test`, `go test ./...`, `npm test`, `cargo test`, or
  `--check`/`check_command`) run **inside the sandbox**. On failure, the agent gets one more round on the same
  branch with the failure output. With `escalate_model` set, the last round uses that model; otherwise the task
  is left to Claude.
- **Running again:** handled tasks are skipped. `--redo ID` deletes the task's branch and starts over. To
  continue on the existing branch, use `review reject`.
- **With Claude Code:** `kapsul skill install` adds the `/kapsul` skill (`--project` installs it for this repo
  only). In Claude Code, type `/kapsul github`: Claude shows the plan and asks for your go-ahead, runs the queue,
  does the `claude`-routed tasks itself, and reviews the rest from the packages only. It does not explore the
  codebase or re-run the tests; that is where the savings come from. It also asks before opening draft PRs.

## Single job

Inside a git repository:

```sh
kapsul run task.md                           # from a task file
kapsul run -m "Fix the failing test in parser_test.go and commit"
echo "Update the README" | kapsul run -
```

For every job kapsul creates a branch `kapsul/<job-id>` checked out in `<repo>.kapsul/<job-id>` next to the
repository. Your checkout and your `main` branch are not touched. When the job is done, review the agent's work
and merge it yourself:

```sh
git log --oneline main..kapsul/20261222-101500
git diff main...kapsul/20261222-101500
git merge kapsul/20261222-101500             # if you like it
git worktree remove ../myrepo.kapsul/20261222-101500
```

Common options:

| Option | Meaning |
|---|---|
| `--id fix-42` | Job id, also the branch name (`kapsul/fix-42`) |
| `--worktree PATH` | Use an existing worktree. Refused on protected branches (`main`, `master`, `dev`, `develop`) |
| `--base origin/dev` | Start point of the new branch |
| `--max-turns 30` | Turn limit (default 60) |
| `--model NAME` | Another model for this job only. `kapsul models` lists the available ones |
| `--profile go` | Tool profile. Detected from project files when omitted (go, node, python, rust, make) |
| `--backend docker` | `auto`, `docker`, `podman`, `macos` |

## Quota and models

```sh
kapsul usage
# Evren platform (live):
#   today 412,880 / 25,000,000 tokens (1.7%), 24,587,120 left; resets 2026-12-23 03:00 (local time)
#   5-minute window: 0 / 2,500,000 tokens, level ok
#   concurrent requests: 0 / 8
#   credits remaining: 1,079.91
kapsul models                  # models on the gateway (* = default)
```

- **The quota comes from the platform.** The daily limit differs per account and can change, so kapsul does not
  hard-code it: it reads the platform's `/v1/quota` live. kapsul's own job log is listed below it (`--offline`:
  that log only). With `quota_threshold = 0.9`, no new job starts once the platform shows 90% used.
- **Models:** the default is `deepseek-v4.1-flash`. Change it with `kapsul init`, or pick another model for one
  job with `--model`. Not every model supports Claude Code's tool use; try a new model on a small job first.
- **Concurrency:** `kapsul usage` shows the platform's concurrent request limit. kapsul runs 2 jobs at a time by
  default; raise it with `max_concurrent`.
- **Data:** prompts and responses are processed by the gateway. Its content filter may refuse security-related
  prompts. Do not put unmasked sensitive data in task text.

## Configuration

`kapsul init` creates the config file; `kapsul doctor` shows where it is: `~/.config/kapsul/config.toml` on Linux
and macOS, `%APPDATA%\kapsul\config.toml` on Windows. Every setting, including `[queue]` and `[[routes]]`
examples, is documented in [examples/config.toml](examples/config.toml).

The API key is not stored in that file. `kapsul init` writes it to a separate `credentials` file only you can
read. You can also pass it as an environment variable (handy for CI):

| Variable | Meaning |
|---|---|
| `EVREN_API_KEY` | Evren API key (the old name `EVREN_API` also works) |
| `EVREN_ENDPOINT` | Gateway endpoint as `host:port`. Default `evren-llmapi.ssyz.org.tr:443` (the old name `EVREN_UC` also works) |
| `EVREN_MODEL`, `EVREN_DAILY_QUOTA`, `EVREN_QUOTA_THRESHOLD` | Override the model and quota settings |
| `KAPSUL_BACKEND`, `KAPSUL_IMAGE`, `KAPSUL_CA_FILE` | Override the sandbox settings |

**Corporate CA:** if the gateway's TLS certificate needs a corporate root, use
`kapsul init --ca-file /path/ca.pem`. Only that one file is exposed to the sandbox.

**Extra toolchains:** the base image has no Go, Rust and so on. Build your own image `FROM kapsul-agent:latest`
([example](examples/Dockerfile.go)) and select it with `[run] image = "..."`. The pre-check tests run in this
image too. The sandbox has no network, so dependencies must be available offline (a `vendor/` directory, or
packages baked into the image).

## All commands

| Command | What it does |
|---|---|
| `kapsul init` | Endpoint, API key, model and daily limit (once) |
| `kapsul run` | Runs one task in the sandbox |
| `kapsul tasks SOURCE` | Lists tasks with their priority and routed model |
| `kapsul queue SOURCE` | Delegates tasks to Evren models, tests them in the sandbox, retries if needed |
| `kapsul review list/show/approve/reject/done/drop` | Reviews and closes delegated tasks |
| `kapsul skill install` | Installs the `/kapsul` skill for Claude Code |
| `kapsul models` | Lists the models on the gateway |
| `kapsul usage` | The platform's live quota and kapsul's job log |
| `kapsul doctor [--network]` | Checks the installation, the sandboxes and the key |
| `kapsul image build` | Rebuilds the agent image |
| `kapsul cleanup` | Removes containers and networks left by interrupted runs |

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | The agent ended with an error, or no result |
| 2 | Usage or configuration error |
| 3 | Quota threshold reached, or the concurrency limit is full |
| 5 | **Security warning:** git hooks or config changed, or another branch moved. Do not run git in that directory before reading the details |
| 130/143 | Stopped by Ctrl-C / SIGTERM |

## Limits

- Draft PRs are opened on GitHub only (with `gh`); GitLab is not supported yet. `--no-pr` approves in any
  repository.
- For now kapsul works with the Evren gateway only; this may change in future versions.
- Review the agent's changes before merging, even when the tests pass; kapsul never merges anything by itself.

## Development

```sh
git clone https://github.com/suleymanozyilmaz/kapsul && cd kapsul
pip install -e .
python -m unittest discover -s tests -t tests
```

Container tests need a running Docker or Podman, and the macOS sandbox tests need macOS. Without them those
tests are skipped. Details in [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
