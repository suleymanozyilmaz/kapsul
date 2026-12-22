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

- The gateway offers several models. `kapsul models` lists them and marks the default with `*`; change it with `kapsul init`. The initial default is `deepseek-v4.1-flash`, with a daily quota of 15M tokens that resets at 03:00. Input and output tokens count against the quota; cache reads do not.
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
