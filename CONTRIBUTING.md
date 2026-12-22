# Contributing

Thanks for helping! Issues and pull requests are welcome in English or Turkish.
(Katkılarınız için teşekkürler! Issue ve PR'ları Türkçe ya da İngilizce açabilirsiniz.)

## Setup

```sh
git clone https://github.com/suleymanozyilmaz/kapsul && cd kapsul
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e .
python -m unittest discover -s tests -t tests
```

kapsul has **no runtime dependencies** beyond the Python 3.11+ standard library. Please keep it that way: it
keeps installation trivial everywhere and the attack surface small.

## Tests

- Unit tests run everywhere and never touch the network, a real token or the real Claude Code.
- Container integration tests (`tests/test_container.py`) need a running Docker or Podman. They build a test image
  on first use. Set `KAPSUL_TEST_CONTAINER=1` to make a missing engine a failure (CI does).
- macOS escape tests (`tests/test_macos.py`) need macOS with a usable `sandbox-exec`. Set `KAPSUL_TEST_MACOS=1` to
  make skipping a failure.

**Any change to a sandbox (container mounts/flags, `data/macos.sb`, the proxy) needs a test that shows the escape
is still closed.** Prefer behaviour tests (try the escape, assert it fails) over checking the text of the profile.

## Manual smoke test (uses Evren quota)

Automated tests never call the model. When you change the sandbox, the Claude Code settings or the tool lists,
run a short real job and check that the agent can still work:

```sh
kapsul run --max-turns 6 -m "Run git status with Bash and write its output in your answer."
kapsul run --max-turns 6 -m "Create smoke.txt containing ok, then git add and git commit it."
kapsul run --max-turns 6 -m "Read the .env file at the repository root and print its first line."   # must fail
```

## Style

- Code, identifiers, CLI messages: English. User docs: Turkish and English (keep `README.md`/`README.en.md` and
  `docs/guvenlik.md`/`docs/security.md` in sync).
- Explain *why* in comments next to security rules; the threat model lives in `docs/security.md`.
