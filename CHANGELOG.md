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
- Model menu in `kapsul init` from the gateway's `/v1/models`; `kapsul models`; `kapsul run --model`.
