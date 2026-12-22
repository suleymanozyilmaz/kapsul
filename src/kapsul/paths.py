"""Per-platform locations for kapsul's config, state (usage log, locks) and caches.

Overrides: KAPSUL_CONFIG_DIR, KAPSUL_STATE_DIR, KAPSUL_CACHE_DIR (tests use these).
"""
import os
import sys
from pathlib import Path

APP = "kapsul"


def _env_dir(name):
    v = os.environ.get(name)
    return Path(v).expanduser() if v else None


def config_dir() -> Path:
    if d := _env_dir("KAPSUL_CONFIG_DIR"):
        return d
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / APP


def state_dir() -> Path:
    if d := _env_dir("KAPSUL_STATE_DIR"):
        return d
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / APP / "state"
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / APP


def cache_dir() -> Path:
    if d := _env_dir("KAPSUL_CACHE_DIR"):
        return d
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / APP / "cache"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / APP
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / APP


def config_file() -> Path:
    return config_dir() / "config.toml"


def credentials_file() -> Path:
    return config_dir() / "credentials"


def usage_log() -> Path:
    v = os.environ.get("KAPSUL_USAGE_LOG")
    return Path(v).expanduser() if v else state_dir() / "usage.jsonl"
