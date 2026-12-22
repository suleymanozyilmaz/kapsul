"""Talking to the Evren gateway from the host (outside any sandbox): model list and quota, never prompts."""
import json
import ssl
from datetime import datetime, timezone
import urllib.error
import urllib.request

from kapsul import __version__


class GatewayError(Exception):
    pass


def _get(base_url: str, path: str, token: str, ca_file: str, timeout: float):
    req = urllib.request.Request(base_url.rstrip("/") + path, headers={
        "Authorization": f"Bearer {token}", "anthropic-version": "2023-06-01", "Accept": "application/json",
        "User-Agent": f"kapsul/{__version__}"})
    ctx = ssl.create_default_context(cafile=ca_file or None) if base_url.startswith("https") else None
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            body = json.loads(e.read().decode("utf-8"))
            detail = (body.get("error") or {}).get("message", "")
        except (ValueError, AttributeError):
            pass
        raise GatewayError(f"HTTP {e.code}" + (f": {detail}" if detail else "")) from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise GatewayError(str(getattr(e, "reason", e))) from None
    return data


def list_models(base_url: str, token: str, ca_file: str = "", timeout: float = 10.0):
    """Model ids from GET <base_url>/v1/models (OpenAI or Anthropic list format: {"data": [{"id": ...}]})."""
    data = _get(base_url, "/v1/models", token, ca_file, timeout)
    items = data.get("data") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise GatewayError("unexpected response from /v1/models")
    ids = [m.get("id") for m in items if isinstance(m, dict) and isinstance(m.get("id"), str)]
    return sorted(dict.fromkeys(ids))


def pick(models, current: str, answer: str) -> str:
    """Interprets the user's answer to the model menu: empty keeps `current`, a number picks from the list,
    anything else is taken as a model name."""
    answer = answer.strip()
    if not answer:
        return current
    if answer.isdigit():
        n = int(answer)
        if 1 <= n <= len(models):
            return models[n - 1]
        raise ValueError(f"choose a number between 1 and {len(models)}")
    return answer


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _time(v):
    if not isinstance(v, str) or not v:
        return None
    try:
        t = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def get_quota(base_url: str, token: str, ca_file: str = "", timeout: float = 10.0) -> dict:
    """The account's live quota from GET <base_url>/v1/quota. Fields kapsul does not know are ignored; missing
    ones are None. The daily limit is the platform's own: it differs per account and changes over time."""
    d = _get(base_url, "/v1/quota", token, ca_file, timeout)
    if not isinstance(d, dict) or _int(d.get("daily_limit_tokens")) is None:
        raise GatewayError("unexpected response from /v1/quota")
    return {
        "daily_used": _int(d.get("daily_used_tokens")),
        "daily_limit": _int(d.get("daily_limit_tokens")),
        "daily_remaining": _int(d.get("daily_remaining_tokens")),
        "daily_reset": _time(d.get("daily_reset_at")),
        "window_used": _int(d.get("used_tokens")),
        "window_cap": _int(d.get("cap")),
        "window_minutes": _int(d.get("window_minutes")),
        "window_reset": _time(d.get("reset_at")),
        "level": d.get("level") if isinstance(d.get("level"), str) else None,
        "credits_remaining": _float(d.get("remaining_cr")),
        "concurrent": _int(d.get("concurrent_requests")),
        "concurrency_limit": _int(d.get("concurrency_limit")),
    }


def describe_quota(q: dict) -> list:
    """Human-readable lines for `kapsul usage` and `kapsul doctor`."""
    out = []
    used, limit, left = q["daily_used"], q["daily_limit"], q["daily_remaining"]
    line = f"today {used or 0:,} / {limit:,} tokens"
    if limit:
        line += f" ({(used or 0) / limit:.1%})"
    if left is not None:
        line += f", {left:,} left"
    if q["daily_reset"]:
        line += f"; resets {q['daily_reset'].astimezone().strftime('%Y-%m-%d %H:%M')} (local time)"
    out.append(line)
    if q["window_cap"]:
        out.append(f"{q['window_minutes'] or '?'}-minute window: {q['window_used'] or 0:,} / {q['window_cap']:,} tokens"
                   + (f", level {q['level']}" if q["level"] else ""))
    if q["concurrency_limit"]:
        out.append(f"concurrent requests: {q['concurrent'] or 0} / {q['concurrency_limit']}")
    if q["credits_remaining"] is not None:
        out.append(f"credits remaining: {q['credits_remaining']:,.2f}")
    return out
