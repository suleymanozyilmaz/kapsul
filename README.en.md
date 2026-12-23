<p align="center">
  <img src="docs/assets/hero.en.svg" width="880" alt="kapsul: The primary model handles planning and review, while helper models handle routine coding tasks in isolated environments.">
</p>

<p align="center">
  <a href="https://github.com/suleymanozyilmaz/kapsul/actions/workflows/ci.yml"><img src="https://github.com/suleymanozyilmaz/kapsul/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/platform-Linux%20%C2%B7%20macOS%20%C2%B7%20Windows-6E56CF" alt="Linux · macOS · Windows">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-D97757" alt="MIT"></a>
</p>

<p align="center"><a href="README.md">Türkçe</a> · <a href="docs/security.md">Security model</a> · <a href="CONTRIBUTING.md">Contributing</a></p>

> **Independent project:** kapsul is not an official component of Evren Platform and is not affiliated with the organization operating the platform. It accesses the Evren LLM API using your own account and API key. All usage is subject to your account terms and the platform's applicable policies.



https://github.com/user-attachments/assets/27463801-3a53-40f4-98fc-578760500aee



## Overview

**kapsul** is an open-source developer tool that integrates the Evren LLM infrastructure into software development workflows through multi-model and AI-agent orchestration.

In workflows powered by Claude Code, the primary model handles planning, architectural evaluation, and review. Routine tasks such as bug fixes, test updates, and smaller coding changes can be delegated to helper models available through the [Evren LLM API](https://evren.ssyz.org.tr). kapsul routes tasks to suitable models using configurable rules, making it possible to use different model capabilities within a single development workflow.

<p align="center">
  <img src="docs/assets/flow.en.svg" width="900" alt="Workflow: The primary model plans tasks; approved tasks are routed to helper models by labels and rules; agents code and run tests in isolated environments; the primary model reviews the result package; and a draft pull request is opened with user approval.">
</p>

Delegated tasks run in workspaces separated from the main Git working directory. When a task finishes, kapsul prepares a review package containing the task description, agent report, test results, and code diff. The user or primary model can review the changes, approve the task, or request another iteration with feedback.

kapsul supports two main workflows:

- **Task queue:** Distributes GitHub issues or tasks from Markdown files according to configured rules, runs them in isolated environments, and prepares the results for review. The `/kapsul` Claude Code skill can manage the workflow from a single session.
- **Single task:** Runs an individual task in an isolated environment with an Evren model using the `kapsul run` command.

## Why kapsul?

Software development tasks do not all require the same model capabilities or resources. A bug fix or test update may call for a different approach than an architectural assessment or security review. kapsul manages this distinction through configurable task routing:

- Routine development tasks can be delegated to suitable helper models available through the Evren LLM API.
- Planning, architectural decisions, and sensitive reviews can remain under the control of the primary model.
- Agent output, test results, and code diffs are collected in a review package; changes are not merged into the main branch without user approval.
- Tasks run in workspaces separated from the main working directory, adding an isolation layer to the development workflow.

## Architecture and workflow

kapsul separates responsibilities between a primary model and helper models:

- **Primary model:** Plans tasks, handles security- or architecture-sensitive work, and reviews the output produced by helper models.
- **Helper models:** Execute routine development tasks that match the configured routing rules.
- **Task routing:** Uses GitHub issue labels and the `[[routes]]` configuration.
- **Review:** Combines task details, test results, and Git diff information into a review package. Changes are not merged into the main branch without approval.

Example execution flow:

```text
kapsul run task.md
  ├─ new branch and workspace:  ../project.kapsul/<task>  (kapsul/<task>)
  ├─ isolated environment:  Docker/Podman container or macOS sandbox-exec
  │    ├─ network:  Evren gateway through the configured proxy
  │    ├─ writes:   task-specific workspace
  │    └─ secrets:  access restricted according to the isolation configuration
  ├─ claude -p  (model: deepseek-v4.1-flash)
  └─ result + usage record + Git integrity check
```

## Security and isolation

kapsul uses operating-system-level isolation mechanisms to separate the agent's task workspace from the main development environment. Supported backends include Docker, Podman, and `sandbox-exec` on macOS.

| Agent capabilities | Operations restricted by the isolation policy |
|---|---|
| Read and modify files in its assigned workspace | Access to the main project directory and other local files |
| Run tests and commit to its own branch | Direct modification of the main working branch |
| Access the Evren gateway through the configured network path | Access to network destinations that are not allowed |
| | Access to sensitive files such as `.env`, `~/.ssh`, and `~/.aws` |

The effective access boundaries depend on the selected backend, operating system, and configuration. In particular, allowing commands to run is not, by itself, a sufficient security boundary: commands such as build and test scripts may execute repository code. Malicious instructions embedded in repository content or issue descriptions can introduce prompt-injection risks. Isolation is designed to reduce these risks, but it should not be treated as an absolute security guarantee.

Review agent-generated code before running or merging it. See the [Security Model](docs/security.md) for security assumptions, backend-specific behavior, and known limitations.

## Multi-model approach

AI models differ in their capabilities and performance across tasks such as code generation, debugging, test authoring, and architectural evaluation. Rather than sending every task to a single model, kapsul allows users to select models based on task type.

In the current release, Claude Code serves as the primary development and review environment, while the Evren LLM API provides access to helper models. Support for additional providers and self-hosted models may be considered in future releases.

- Use [`[[routes]]` rules](examples/config.toml) to decide which models handle specific tasks. The example configuration routes tasks labeled `security` to Claude; these rules can be adjusted to fit your workflow.
- The Evren gateway applies its own content filters and may reject certain prompts.
- kapsul does not attempt to bypass model or platform safety controls. Use it only for legitimate development work on systems you are authorized to access.

## Evren ecosystem and integration

kapsul is designed to make the Evren LLM infrastructure easier to use with software development tools and automation workflows. Evren's [LLM Inference service](https://evren.ssyz.org.tr/llm-inference) provides a common API integration point for accessing different models. The [Explore page](https://evren.ssyz.org.tr/explore) is a starting point for discovering the model options available on the platform.

kapsul combines this infrastructure with task routing and isolated agent execution. Instead of integrating individual models into each development tool, developers can manage model selection by task type through kapsul's configuration.

The project's ecosystem goals are to:

- Make Evren LLM services easier to integrate into existing software development workflows.
- Support task-based use and evaluation of different models.
- Encourage new development, testing, and automation scenarios built on the Evren infrastructure.
- Contribute to the growth of Evren's developer ecosystem through an open-source integration layer.

kapsul is an independent open-source project, not an official Evren Platform product or component. Platform access is provided through each user's own account and API key.

## Installation

### Requirements

- Python 3.11 or later
- Git
- An Evren account and an LLM API key obtained from the Evren console
- One of the isolation options listed below:

| Operating system | Supported isolation tools |
|---|---|
| Linux | Docker or Podman |
| Windows | Docker Desktop (WSL 2 with Linux containers) or Podman Desktop |
| macOS | Docker Desktop, Podman, or the built-in `sandbox-exec` |

### Optional components

- **[GitHub CLI](https://cli.github.com) (`gh`):** Required to read GitHub issues and open draft pull requests.
- **Claude Code:** Required locally for the `/kapsul` skill and the macOS `sandbox-exec` backend. Claude Code is already included in the container image.

### Install

kapsul is installed with [pipx](https://pipx.pypa.io). On macOS, if you do not have pipx, install it first and then open a new terminal (for other systems, see the pipx documentation):

```sh
brew install pipx && pipx ensurepath
```

Install and configure kapsul:

```sh
pipx install git+https://github.com/suleymanozyilmaz/kapsul   # alternative: uv tool install git+https://...
kapsul init                # configures the API key, prompts for a model, and reads the daily quota
kapsul doctor --network    # checks the installation and API connectivity
```

The `kapsul-agent` container image is created locally on first use. It includes Claude Code, Git, Python 3, and make. To build the image in advance:

```sh
kapsul image build
```

## Working with a task queue

In this mode, kapsul reads GitHub issues or a local Markdown task list, orders tasks by priority and routing rules, runs them with helper models, and makes the results available for review.

<p align="center"><img src="docs/assets/terminal.svg" width="760" alt="Example terminal session showing kapsul tasks, queue, and review commands"></p>

```sh
kapsul tasks github            # lists tasks, priorities, and target models
kapsul queue github            # runs tasks and collects test results
kapsul review list             # lists task states and usage information
kapsul review show gh-42       # displays the task, agent report, test results, and diff
kapsul review approve gh-42    # pushes the branch and opens a draft PR (--no-pr: approve without opening a PR)
kapsul review reject gh-42 -m "Handle the empty-list case as well"   # reruns the task with feedback
kapsul review done gh-43       # closes a task completed by the primary model
kapsul review drop gh-43       # abandons a task; use --clean to delete its branch as well
```

### Task sources and filters

- **Source:** `github` (open issues in the current repository), `github:owner/repository`, or a local Markdown file/directory. In Markdown files, each `## ` heading represents a task. Optional `labels:` and `id:` fields can be added ([example](examples/tasks.md)). Use `--label bug`, `--only a,b`, and `--limit 20` to filter tasks.
- **Routing:** Uses the `[[routes]]` rules in the configuration. Issue labels are evaluated in order, and the first matching rule is applied. For example: `bug` → deepseek, `feature` → glm, `security`/`architecture` → `claude`. Tasks routed to `claude` are not delegated to a helper model; they are handled in the Claude Code session. Tasks that do not match a rule use the default model.
- **Priority:** Tasks are ordered by the following labels: `p0` > `critical` > `p1` > `high` > `p2` > `medium` > `p3` > `low`. The number of concurrent tasks is limited by `max_concurrent` (default: 2).
- **Tests:** Project tests (`make test`, `go test ./...`, `npm test`, `cargo test`, or `--check`/`check_command`) run inside the isolated environment. If tests fail, the agent can retry on the same branch using the error output. If `escalate_model` is configured, the final attempt uses that model; otherwise, the task is handed back to Claude.
- **Reruns:** Previously processed tasks are skipped by default. `--redo ID` deletes the task branch and starts the task again. Use `review reject` to continue working on an existing branch with feedback.
- **Claude Code integration:** Run `kapsul skill install` to install the `/kapsul` skill (`--project` installs it for the current repository only). When `/kapsul github` is run in Claude Code, Claude presents the task plan and asks for approval. It then processes the queue, handles tasks routed to `claude`, and reviews helper-model results using their review packages. User approval is also required before a draft PR is opened.

## Running a single task

From inside a Git repository, start a task using one of the following methods:

```sh
kapsul run task.md
kapsul run -m "Fix the failing test in parser_test.go and create a commit"
echo "Update the README" | kapsul run -
```

For each task, kapsul creates a branch named `kapsul/<task-id>` and checks it out in a workspace next to the repository at `<repository>.kapsul/<task-id>`. This keeps the main working directory and `main` branch separate from the agent's changes. When the task is complete, review the changes and merge them yourself if appropriate:

```sh
git log --oneline main..kapsul/20261222-101500
git diff main...kapsul/20261222-101500
git merge kapsul/20261222-101500
git worktree remove ../project.kapsul/20261222-101500
```

### Common options

| Option | Description |
|---|---|
| `--id fix-42` | Task ID; also used as the branch name (`kapsul/fix-42`). |
| `--worktree PATH` | Uses an existing working directory. Not available on protected branches (`main`, `master`, `dev`, `develop`). |
| `--base origin/dev` | Sets the starting point for the new branch. |
| `--max-turns 30` | Sets the agent turn limit (default: 60). |
| `--model NAME` | Selects a model for this task only. List available models with `kapsul models`. |
| `--profile go` | Selects a tool profile. If omitted, kapsul detects `go`, `node`, `python`, `rust`, or `make` from project files. |
| `--backend docker` | Selects the isolation backend: `auto`, `docker`, `podman`, or `macos`. |

## Quotas and models

```sh
kapsul usage
# Evren platform (live):
#   today 412,880 / 25,000,000 tokens (1.7%), 24,587,120 left; resets 2026-12-23 03:00 (local time)
#   5-minute window: 0 / 2,500,000 tokens, level ok
#   concurrent requests: 0 / 8
#   credits remaining: 1,079.91
kapsul models                  # lists models available through the gateway (* = default)
```

- **Quota information:** Daily limits are account-specific and may change. kapsul reads the current limit from the platform's `/v1/quota` endpoint instead of storing a fixed value. kapsul's local task-usage record is also displayed below the platform quota. Use `--offline` to display only the local record. Setting `quota_threshold = 0.9` prevents new tasks from starting when platform usage reaches 90%.
- **Model selection:** The default model is `deepseek-v4.1-flash`. Change it with `kapsul init`, or select a model for an individual task with `--model`. Not every model supports Claude Code's tool-use workflow; test new models with a small, low-risk task first.
- **Concurrency:** `kapsul usage` displays the concurrent-request limit reported by the platform. kapsul runs two tasks concurrently by default. Change this with `max_concurrent`.
- **Data handling:** Prompts and responses are processed through the Evren gateway. Its content filters may reject some security-related prompts. Do not include unmasked sensitive information in task descriptions.

## Configuration

`kapsul init` creates the configuration file. Run `kapsul doctor` to locate it:

- Linux and macOS: `~/.config/kapsul/config.toml`
- Windows: `%APPDATA%\kapsul\config.toml`

All settings, including documented `[queue]` and `[[routes]]` examples, are available in [examples/config.toml](examples/config.toml).

The API key is not stored in the configuration file. `kapsul init` writes it to a separate `credentials` file that is readable only by the current user. You can also provide the key through an environment variable, which is useful in CI environments.

| Variable | Description |
|---|---|
| `EVREN_API_KEY` | Evren API key (`EVREN_API` is also supported as a legacy name). |
| `EVREN_ENDPOINT` | Gateway address in `host:port` format. Default: `evren-llmapi.ssyz.org.tr:443` (`EVREN_UC` is also supported as a legacy name). |
| `EVREN_MODEL`, `EVREN_DAILY_QUOTA`, `EVREN_QUOTA_THRESHOLD` | Override model and quota settings. |
| `KAPSUL_BACKEND`, `KAPSUL_IMAGE`, `KAPSUL_CA_FILE` | Override isolation backend and image settings. |

**Enterprise CA certificate:** If the gateway's TLS certificate requires an internal root certificate, use `kapsul init --ca-file /path/to/ca.pem`. This file is made available to the isolated environment separately.

**Additional toolchains:** The default image does not include toolchains such as Go or Rust. If you need them, build a custom image using `FROM kapsul-agent:latest` ([example](examples/Dockerfile.go)) and select it with `[run] image = "..."`. Preflight tests also run in the selected image. Because network access is restricted inside the isolated environment, dependencies must be available in advance (for example, in a `vendor/` directory or installed in the image).

## CLI reference

| Command | Description |
|---|---|
| `kapsul init` | Configures the gateway endpoint, API key, model, and daily quota. |
| `kapsul run` | Runs a single task in an isolated environment. |
| `kapsul tasks SOURCE` | Lists tasks with their priorities and target models. |
| `kapsul queue SOURCE` | Distributes tasks across models, runs tests in isolation, and retries when needed. |
| `kapsul review list/show/approve/reject/done/drop` | Reviews delegated tasks and manages their states. |
| `kapsul skill install` | Installs the `/kapsul` skill for Claude Code. |
| `kapsul models` | Lists models available through the gateway. |
| `kapsul usage` | Displays platform quota and kapsul's local task-usage record. |
| `kapsul doctor [--network]` | Checks the installation, isolation tools, and API connectivity. |
| `kapsul image build` | Builds the agent container image. |
| `kapsul cleanup` | Removes leftover containers and networks from interrupted tasks. |

## Exit codes

| Code | Description |
|---|---|
| `0` | Completed successfully. |
| `1` | The agent failed or no result was produced. |
| `2` | Usage or configuration error. |
| `3` | The quota threshold was reached or the concurrent-task limit is full. |
| `5` | **Security warning:** Git hooks or configuration changed, or another branch was moved. Do not run Git commands in the affected directory until you have reviewed the details. |
| `130` / `143` | Process interrupted by Ctrl-C or SIGTERM. |

## Limitations

- Draft pull request creation is currently supported only on GitHub through the GitHub CLI (`gh`). GitLab integration is not yet available. Use `--no-pr` to approve without creating a pull request.
- The current release works only with the Evren gateway.
- Passing tests does not, by itself, guarantee that generated changes are correct or secure. Review all changes before merging. kapsul does not automatically merge changes into the main branch.

## Development

```sh
git clone https://github.com/suleymanozyilmaz/kapsul && cd kapsul
pip install -e .
python -m unittest discover -s tests -t tests
```

Container tests require a working Docker or Podman installation. macOS isolation tests can only run on macOS. Tests that require unavailable environments are skipped. See [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidelines and additional details.

## License

[MIT](LICENSE)
