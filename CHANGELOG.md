# Changelog

## 0.1.0 (unreleased)

First open-source release, based on the private `evren-ajan` scripts.

- `kapsul` CLI: `init`, `run`, `usage`, `doctor`, `image build`, `cleanup`.
- Container backend (Docker/Podman) for Linux, macOS and Windows: internal network + proxy container,
  read-only root, dropped capabilities, read-only git hooks/config, hidden secret files.
- macOS `sandbox-exec` backend, ported from `evren-ajan`.
- Automatic worktree + branch per job; protected-branch guard; git integrity check after each run.
- Tool profiles detected from the project (go, node, python, rust, make).
- Local usage log, daily quota threshold, concurrency limit.
- Live quota from the Evren platform (`/v1/quota`): `kapsul usage` (`--offline` for the local log),
  `kapsul doctor --network`, the pre-start threshold check and `kapsul init` use it. The daily limit is no
  longer fixed at 15M; `--redo` starts a task over; the review package lists the reviewer's feedback.
- Backlog mode: `kapsul tasks`, `kapsul queue`, `kapsul review` (show/approve/reject/done/drop) with label
  routing, priority labels, in-sandbox checks, retry with the failure output, escalation, draft PRs; GitHub
  Issues or local markdown as the source; `/kapsul` Claude Code skill (`kapsul skill install`).
- Model menu in `kapsul init` from the gateway's `/v1/models`; `kapsul models`; `kapsul run --model`.
