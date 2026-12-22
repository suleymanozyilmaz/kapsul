"""Configuration: defaults < config.toml < environment variables < command-line flags.

The Evren token never lives in config.toml. It is read, in order, from:
  1. EVREN_API_KEY (or the legacy EVREN_API) environment variable,
  2. the credentials file next to config.toml (written by `kapsul init`, mode 0600).
"""
import os
import re
import sys
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from kapsul import paths

DEFAULT_ENDPOINT = "evren-llmapi.ssyz.org.tr:443"
DEFAULT_MODEL = "deepseek-v4.1-flash"
DEFAULT_IMAGE = "kapsul-agent:latest"
BACKENDS = ("auto", "docker", "podman", "macos", "none")


class ConfigError(Exception):
    pass


@dataclass
class Config:
    # [evren]
    endpoint: str = DEFAULT_ENDPOINT   # host:port of the Evren gateway (Anthropic Messages API at /v1/messages)
    model: str = DEFAULT_MODEL
    daily_quota: int = 15_000_000      # tokens/day (input + output; cache reads not counted). 0 = unlimited
    quota_threshold: float = 0.0       # 0 = no local cutoff; 0.9 = refuse to start at 90% of daily_quota
    quota_reset: str = "03:00"         # local time at which the gateway resets the daily quota
    max_concurrent: int = 2            # gateway allows ~2 concurrent requests per account and model
    ca_file: str = ""                  # corporate CA bundle for the gateway's TLS, if needed
    # [run]
    backend: str = "auto"
    max_turns: int = 60
    profiles: list = field(default_factory=list)   # empty = auto-detect from project files
    image: str = DEFAULT_IMAGE
    memory: str = "4g"                 # container memory limit ("" = no limit)
    cpus: str = ""                     # container CPU limit ("" = no limit)
    protected_branches: list = field(default_factory=lambda: ["main", "master", "dev", "develop"])
    worktree_root: str = ""            # where `kapsul run` creates worktrees; default: <repo>.kapsul next to the repo
    extra_allowed_tools: list = field(default_factory=list)
    extra_disallowed_tools: list = field(default_factory=list)

    @property
    def endpoint_host(self) -> str:
        return self.endpoint.rsplit(":", 1)[0]

    @property
    def base_url(self) -> str:
        host, port = self.endpoint.rsplit(":", 1)
        return f"https://{host}" if port == "443" else f"https://{host}:{port}"


SECTIONS = {
    "evren": ["endpoint", "model", "daily_quota", "quota_threshold", "quota_reset", "max_concurrent", "ca_file"],
    "run": ["backend", "max_turns", "profiles", "image", "memory", "cpus", "protected_branches", "worktree_root",
            "extra_allowed_tools", "extra_disallowed_tools"],
}

ENV = {
    "EVREN_ENDPOINT": "endpoint", "EVREN_UC": "endpoint",
    "EVREN_MODEL": "model",
    "EVREN_DAILY_QUOTA": "daily_quota",
    "EVREN_QUOTA_THRESHOLD": "quota_threshold",
    "KAPSUL_BACKEND": "backend",
    "KAPSUL_IMAGE": "image",
    "KAPSUL_CA_FILE": "ca_file",
}


def normalize_endpoint(value: str) -> str:
    """Accepts host, host:port, https://host[:port][/path]; returns host:port (default port 443)."""
    v = value.strip()
    v = re.sub(r"^https?://", "", v).split("/", 1)[0]
    if not v:
        return ""
    if not re.search(r":\d+$", v):
        v += ":443"
    host = v.rsplit(":", 1)[0]
    if not re.fullmatch(r"[A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\]", host):
        raise ConfigError(f"invalid Evren endpoint: {value!r} (expected host:port)")
    return v


def _coerce(name, value):
    kind = {f.name: f.type for f in fields(Config)}[name]
    try:
        if kind in (int, "int"):
            return int(value)
        if kind in (float, "float"):
            return float(value)
        if kind in (list, "list"):
            if isinstance(value, str):
                return [x.strip() for x in value.split(",") if x.strip()]
            return list(value)
        return str(value)
    except (TypeError, ValueError):
        raise ConfigError(f"invalid value for {name}: {value!r}") from None


def load(path: Path | None = None, env=None) -> Config:
    env = os.environ if env is None else env
    cfg = Config()
    path = path or paths.config_file()
    if path.exists():
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"{path}: {e}") from None
        for section, keys in SECTIONS.items():
            for key, value in (data.get(section) or {}).items():
                if key not in keys:
                    raise ConfigError(f"{path}: unknown key [{section}] {key}")
                setattr(cfg, key, _coerce(key, value))
    for var, key in ENV.items():
        if env.get(var):
            setattr(cfg, key, _coerce(key, env[var]))
    cfg.endpoint = normalize_endpoint(cfg.endpoint) if cfg.endpoint else ""
    validate(cfg)
    return cfg


def validate(cfg: Config):
    if cfg.backend not in BACKENDS:
        raise ConfigError(f"backend must be one of {', '.join(BACKENDS)}: {cfg.backend!r}")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", cfg.quota_reset):
        raise ConfigError(f"quota_reset must be HH:MM: {cfg.quota_reset!r}")
    if not 0 <= cfg.quota_threshold <= 1:
        raise ConfigError("quota_threshold must be between 0 and 1")
    if cfg.max_turns < 1 or cfg.max_concurrent < 0:
        raise ConfigError("max_turns must be >= 1 and max_concurrent >= 0")


def load_token(env=None, credentials=True) -> str:
    env = os.environ if env is None else env
    for var in ("EVREN_API_KEY", "EVREN_API"):
        if env.get(var, "").strip():
            return env[var].strip()
    f = paths.credentials_file()
    if credentials and f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*(?:export\s+)?(EVREN_API_KEY|EVREN_API)\s*=\s*(.*)$", line)
            if m:
                return m.group(2).strip().strip("'\"")
    return ""


def _toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'


def dump(cfg: Config) -> str:
    out = ["# kapsul configuration. Reference: https://github.com/suleymanozyilmaz/kapsul#configuration", ""]
    for section, keys in SECTIONS.items():
        out.append(f"[{section}]")
        out += [f"{k} = {_toml_value(getattr(cfg, k))}" for k in keys]
        out.append("")
    return "\n".join(out)


def write_private(path: Path, text: str):
    """Writes a file readable only by the current user (0600 on POSIX; per-user profile dir on Windows)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform != "win32":
        os.chmod(path.parent, 0o700)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)
