"""Talking to the Evren gateway from the host (outside any sandbox): only to list the available models."""
import json
import ssl
import urllib.error
import urllib.request

from kapsul import __version__


class GatewayError(Exception):
    pass


def list_models(base_url: str, token: str, ca_file: str = "", timeout: float = 10.0):
    """Model ids from GET <base_url>/v1/models (OpenAI or Anthropic list format: {"data": [{"id": ...}]})."""
    req = urllib.request.Request(base_url.rstrip("/") + "/v1/models", headers={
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
