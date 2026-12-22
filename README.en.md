# kapsul

**Run Claude Code agents through the Evren LLM gateway, inside a sandbox.**

[Türkçe](README.md) · [Security model](docs/security.md) · [Contributing](CONTRIBUTING.md)

kapsul hands a task ("fix this test and commit") to Claude Code and runs the agent in a sandbox. The agent can write only to its own git worktree, reach only the Evren gateway on the network, and never see your `.env` files, `~/.ssh` or other credentials. Token usage is tracked against the gateway's daily quota.

```text
kapsul run task.md
  ├─ new branch + worktree:  ../myrepo.kapsul/<job>  (kapsul/<job>)
  ├─ sandbox:  Docker/Podman container  or  macOS sandbox-exec
  │    ├─ network: filtering proxy → Evren gateway only
  │    ├─ writes:  the worktree + its own branch only
  │    └─ hidden:  .env, secrets/, ~/.ssh, ~/.aws ...
  ├─ claude -p  (model: deepseek-v4.1-flash)
  └─ result + usage log + git integrity check
```

## Why?

Claude Code's tool allow list is not a security boundary. Allowed commands (`make`, `npm run`, `go test`) run project code with your rights. A prompt injection can use them to read `.env`, talk to the network or plant a git hook. kapsul moves the boundary to the operating system. See the [security model](docs/security.md).

## Install

Requirements: Python 3.11+, git, and one of these sandboxes:

| OS | Sandbox |
|---|---|
| Linux | Docker or Podman |
| Windows | Docker Desktop (WSL 2) or Podman Desktop |
| macOS | Docker Desktop / Podman, or the built-in `sandbox-exec` (nothing to install) |

```sh
pipx install kapsul        # or: uv tool install kapsul  /  pip install --user kapsul
kapsul init                # asks for your Evren token, lets you pick a model
kapsul doctor              # checks that everything is in place
```

kapsul builds the container image (`kapsul-agent`: Claude Code, git, python3, make) locally on the first run, or when you run `kapsul image build`. The macOS `sandbox-exec` backend uses the `claude` installed on your machine.

## Usage

Inside a git repository:

```sh
kapsul run task.md
kapsul run -m "Fix the failing test in parser_test.go and commit"
echo "Update the README" | kapsul run -
```

For each job, kapsul creates a new branch `kapsul/<job-id>` and checks it out in a worktree at `<repo>.kapsul/<job-id>` next to the repository. Your checkout and `main` are never touched. Review the work afterwards, then merge it yourself:

```sh
git log --oneline main..kapsul/20261222-101500
git diff main...kapsul/20261222-101500
git merge kapsul/20261222-101500
git worktree remove ../myrepo.kapsul/20261222-101500
```

| Option | Meaning |
|---|---|
| `--id fix-42` | job id and branch name (`kapsul/fix-42`) |
| `--worktree PATH` | use an existing worktree (not on a protected branch: `main`, `master`, `dev`, `develop`) |
| `--base origin/dev` | start point of the new branch |
| `--max-turns 30` | turn limit (default 60) |
| `--model NAME` | another model for this job only; `kapsul models` lists them |
| `--profile go` | tool profile; detected from project files by default (go, node, python, rust, make) |
| `--backend docker` | `auto`, `docker`, `podman`, `macos` |

`kapsul usage` shows today's usage against the quota and the jobs that ran.

## Backlog: delegate to Evren, review with Claude

With many issues, hand the routine ones (bug fixes, small features) to cheaper Evren models and let Claude only
review the results. This saves Claude tokens.

```text
kapsul tasks github            # plan: priority (from labels) + model (from rules)
kapsul queue github            # delegate → test in the sandbox → retry with the failure → escalate if set
kapsul review show gh-42       # the compact package Claude reads: task, agent report, check, diff
kapsul review approve gh-42    # pushes the branch, opens a draft PR
kapsul review reject gh-42 -m "Also handle the empty list"     # one more Evren round
```

- **Sources:** `github` (open issues of the current repo), `github:owner/repo`, or a local markdown file or
  directory ([examples/tasks.md](examples/tasks.md)).
- **Routing:** `[[routes]]` rules in the config; the first rule matching an issue label wins, for example
  `bug` → deepseek, `feature` → glm, `security`/`architecture` → `claude`. Tasks routed to `claude` are not
  delegated: Claude does them in the session.
- **Priority:** from labels `p0` > `critical` > `p1` > `high` > `p2` > ...; tasks run in that order, at most 2 at
  a time.
- **Pre-check:** the project's tests (`make test`, `go test ./...`, `npm test`, `cargo test`, or
  `check_command`) run **inside the sandbox**. On failure, the agent gets one more round on the same branch with
  the failure output; with `escalate_model` set, the last round uses that model.
- **With Claude Code:** `kapsul skill install` adds the `/kapsul` skill. In Claude Code, type `/kapsul github`:
  Claude shows the plan, asks for your go-ahead, runs the queue, does the `claude`-routed tasks itself, and
  reviews the results from the packages only. It also asks before opening draft PRs.

## Configuration

`kapsul init` writes the config file. `kapsul doctor` prints where it is: `~/.config/kapsul/config.toml` on Linux and macOS, `%APPDATA%\kapsul\config.toml` on Windows. Every setting is documented in [examples/config.toml](examples/config.toml).

The token is never stored in that file. `kapsul init` writes it to a separate `credentials` file that only you can read. You can also set it in the environment, for example in CI:

| Variable | Meaning |
|---|---|
| `EVREN_API_KEY` | Evren token (legacy name `EVREN_API` also works) |
| `EVREN_ENDPOINT` | gateway `host:port`, default `evren-llmapi.ssyz.org.tr:443` (legacy name `EVREN_UC` also works) |
| `EVREN_MODEL`, `EVREN_DAILY_QUOTA`, `EVREN_QUOTA_THRESHOLD` | override the model and quota settings |
| `KAPSUL_BACKEND`, `KAPSUL_IMAGE`, `KAPSUL_CA_FILE` | override the sandbox settings |

**Corporate CA:** if the gateway's TLS needs a corporate root certificate, use `kapsul init --ca-file /path/ca.pem`. Only that one file is exposed to the sandbox.

**Extra toolchains:** the base image has no Go or Rust. Build your own image `FROM kapsul-agent:latest` ([example](examples/Dockerfile.go)) and select it with `[run] image = "..."`. The sandbox has no network access, so dependencies must already be there (a `vendor/` dir, or packages baked into the image).

## Evren notes

- The gateway offers several models. `kapsul models` lists them and marks the default with `*`; change it with `kapsul init`. The initial default is `deepseek-v4.1-flash`. The daily token limit differs per account and can change, so kapsul does not hard-code it: it reads the platform's `/v1/quota`. `kapsul usage` shows today's usage, what is left, the reset time, the 5-minute window, the concurrency limit and remaining credits, live. `kapsul init` takes the limit from there too and asks only if the platform does not answer (`--daily-quota N` also works). With `quota_threshold` set, every job checks the platform's counter before it starts.
- The gateway was seen to serve at most 2 concurrent requests per account and model, so kapsul runs at most 2 jobs at a time (`max_concurrent`).
- The local log is approximate; the gateway's own counter is authoritative. With `quota_threshold = 0.9`, no new job starts once 90% of the quota is used.
- The gateway processes prompts and responses, and its content filter may refuse security-related prompts. Do not put unmasked sensitive data in tasks.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | success |
| 1 | the agent ended with an error, or no result |
| 2 | usage or configuration error |
| 3 | quota threshold reached, or concurrent job limit |
| 5 | **security warning**: git hooks or config changed, or another branch moved. Read the message before you run git in that worktree |
| 130/143 | interrupted (Ctrl-C / SIGTERM) |

## Development

```sh
git clone https://github.com/suleymanozyilmaz/kapsul && cd kapsul
pip install -e .
python -m unittest discover -s tests -t tests
```

Container tests need a running Docker or Podman, and macOS sandbox tests need macOS. Without them, those tests are skipped. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
