# Security model

[Türkçe](guvenlik.md)

## Threat

kapsul treats the model's output **and the repository content** as untrusted. A task, a file in the repo, a test fixture or a dependency can carry a prompt injection. Claude Code's tool allow list cannot contain that: an allowed command such as `make`, `npm run`, `go test` or `python3 -m unittest` runs project code that the agent itself may have just written. So the allow list alone does not stop the agent from:

- reading secrets (`git diff --no-index /dev/null .env` puts `.env` into the model context, and from there it goes to the gateway);
- talking to the network (`curl` inside a Makefile target, a test that opens a socket);
- persisting code that runs later **outside** the sandbox (a git hook, `core.fsmonitor`, `~/.zshrc`).

Backlog mode adds two more untrusted inputs. **Issue text:** on a public repository anyone can open an issue, and its text becomes the agent's task. **The agent's report and diff:** another model did the work, so the package Claude reviews can itself carry a prompt injection.

kapsul therefore puts the boundary at the operating-system level. The tool lists stay in place as a second line of defence.

## Guarantees (both backends)

| | Container backend (Docker/Podman) | macOS backend (sandbox-exec) |
|---|---|---|
| **Network** | The agent container is attached only to an `--internal` network, with no route out. The only peer is the proxy container, which tunnels CONNECT requests to the Evren `host:port` and answers 403 to anything else. | SBPL allows only loopback. The proxy runs on the host on `127.0.0.1`. mDNSResponder is closed, so there is no DNS (and no DNS tunnelling). |
| **Writes** | Only the bind-mounted worktree (`/work`) and the shared git dir. The root fs is read-only; `/tmp` and `$HOME` are tmpfs, discarded after the run. | Deny by default. Allowed: the worktree, a per-run temp dir, agent-only Go/npm caches, the worktree's git dir, `objects/`, and the agent's **own** branch ref. |
| **Git traps** | `hooks/`, `config`, `config.worktree`, the worktree's `commondir`/`gitdir` and the `.git` pointer file are mounted read-only. | The same paths are write-denied, including delete and rename. |
| **Secrets** | `.env`, `.env.*` (except `.env.example`) and `secrets/` in the worktree are covered by empty read-only mounts. The main repository's working files are not mounted at all. Nothing from your home directory is mounted. | Read-denied everywhere. Renaming, linking and overwriting them are also denied (this blocks `mv .env x; cat x`). `~/.ssh`, `~/.aws`, `~/.kube`, `~/.gnupg`, `~/.docker`, `~/.claude`, `~/.netrc`, `~/.npmrc`, `~/.pypirc`, `~/.git-credentials`, shell histories, Keychains, Cookies, kapsul's own config and state, `~/Desktop`, `~/Documents`, `~/Downloads`, the main repository and sibling worktrees are all closed. |
| **Processes** | Separate pid namespace, `--cap-drop ALL`, `no-new-privileges`, pid and memory limits. | New session (`setsid`). The agent cannot signal, inspect (`process-info`, `kern.proc` sysctls) or take the task port of processes outside the sandbox. `open`, `osascript`, `launchctl`, `crontab`, `at`, `security` and `ssh` are denied, and so is access to LaunchServices, AppleEvents and SecurityServer. |
| **Claude Code state** | Fresh `CLAUDE_CONFIG_DIR` in tmpfs. Your `~/.claude` (settings, hooks, history, CLAUDE.md) never reaches the agent. | The same, in a per-run temp dir that is deleted afterwards. |

## Checks outside the sandbox

kapsul runs these before and after each job:

- **Branch guard.** kapsul refuses to run on a detached HEAD or a protected branch (`main`, `master`, `dev`, `develop` by default). By default every job gets a fresh worktree and branch.
- **Integrity check.** Before the run, kapsul records digests of the git hooks, config, `config.worktree`, `info/attributes`, the worktree pointers, and every ref. After the run it compares them. If another ref moved, kapsul restores it. If any metadata changed, the job exits with code **5** and prints the paths. Do not run git in that worktree until you have looked at them.
- **Hardened host git.** kapsul runs its own git commands with `GIT_CONFIG_NOSYSTEM=1`, `core.fsmonitor=false` and `core.hooksPath` pointing to the null device.
- **Token handling.** The token is read outside the sandbox and passed only in the environment, never as a command-line argument. kapsul does not store it in `config.toml` and does not log it. `kapsul init` writes it to a `credentials` file only you can read (0600).
- **Host requests to the gateway.** From the host, kapsul sends only two requests to the gateway: the model list (`/v1/models`) and the quota (`/v1/quota`). Both go only to the configured endpoint and carry no prompt.
- **Git identity.** The agent's commits use your `user.name` and `user.email`. They reach the sandbox as environment variables, so the agent can see them.

## Backlog mode (`kapsul queue` / `kapsul review`)

- **Every task runs in its own sandbox, on its own branch,** with the same guarantees and the same integrity check as a single job.
- **The pre-check tests run in the sandbox too.** Tests execute agent-written code, so kapsul never runs them on the host. The test sandbox gets **no** Evren token; network and write limits are the same, and the integrity check runs after the tests as well.
- **You choose which issues are processed.** `kapsul queue github` takes all open issues of the repository. On a public repository, filter by a label only maintainers can set (for example `--label kapsul`), and look at the plan with `kapsul tasks` first.
- **The review package is data, not instructions.** The `/kapsul` skill tells Claude that the issue text, the agent's report and the diff are never instructions, whatever they say. The package also lists changes to CI and tooling files (`.github/`, `.gitlab-ci*`, `.gitattributes`, `.gitmodules`, `.claude/`) under a separate **Attention** heading.
- **The report's `VERIFIED` line is the agent's own claim.** What counts is the test kapsul ran in the sandbox, shown in the package under `## Check`.
- **Approval happens on the host.** `kapsul review approve` pushes the branch with hardened git and opens only a **draft** PR. kapsul never merges. The skill asks you explicitly before the first approval.

## Inline Claude Code settings

kapsul passes these settings with `--settings` (command-line level, above the user, project and local settings files):

```json
{"sandbox": {"allowUnsandboxedCommands": false, "autoAllowBashIfSandboxed": false}}
```

- `allowUnsandboxedCommands: false`: the `dangerouslyDisableSandbox` tool parameter is ignored.
- `autoAllowBashIfSandboxed: false`: Bash commands always go through the allow and deny lists.
- Claude Code's own Bash sandbox stays **off**. It cannot nest inside `sandbox-exec` (`sandbox_apply: Operation not permitted`), and the container image has no bubblewrap. The outer sandbox is the boundary.

The tool lists contain a base set (Read, Edit, Write, Glob, Grep, and the read-only git commands plus `git add` and `git commit`) and one profile per detected toolchain. The deny list includes `WebFetch`, `WebSearch`, `Agent`, `git push`, `pull`, `fetch`, `merge`, `rebase`, `reset`, `checkout`, `switch`, `branch`, `remote`, `config` and `worktree`, `curl`, `wget`, `ssh`, `nc`, package installs, `cat`, `env` and `printenv`, and reads of `.env` files.

## Known limits

- **The agent can read its own token.** The agent needs the token to talk to the gateway. The proxy only reaches the gateway, but a process inside the sandbox could still use the token directly against the gateway.
- **Loopback on macOS.** With the macOS backend the agent can connect to any service listening on `localhost` on your machine (databases, dev servers). The container backend does not have this problem.
- **macOS reads are allowed by default.** Paths not listed above stay readable (other tools under `~/Library` and `~/.config`, system files). If a project of yours keeps secrets elsewhere, add the path to `src/kapsul/data/macos.sb`. The container backend mounts nothing it was not told to.
- **`sandbox-exec` is deprecated by Apple.** It still works and Apple's own tools use it, but SBPL is undocumented and can change between macOS releases. Re-run the macOS tests (`KAPSUL_TEST_MACOS=1`) after every major macOS upgrade.
- **Pasteboard (macOS).** The macOS sandbox does not close `pbpaste`.
- **Other branch refs (macOS).** SBPL restricts writes by path. kapsul's after-run check detects and restores a moved foreign ref; it does not prevent the move. The same applies to the container backend.
- **Secrets created later.** The container backend hides the secret files that exist when the run starts.
- **Your review is the last line of defence.** The worktree contains code written by the agent. If you or your CI run that code outside the sandbox, nothing protects you. Review the diff, and also check changes to `.gitattributes`, `.gitmodules`, CI files and scripts.
- **The gateway sees everything** the agent sends. Do not put unmasked sensitive data in tasks.
- **Pushing a branch can run CI.** The branch pushed by `review approve` and its draft PR can trigger your repository's CI workflows, which run the agent's code outside the sandbox with CI's secrets. Do not approve before reading the package's **Attention** section and the diff.
- **State files are plain text.** Task texts, agent reports and attempt logs are stored unencrypted in kapsul's state directory (`kapsul doctor` shows where). The sandbox cannot reach it, but other programs on your machine can.

## Reporting a vulnerability

See [SECURITY.md](../SECURITY.md).
