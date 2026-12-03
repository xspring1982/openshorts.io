"""Server-side model settings (self-host).

The dashboard used to keep the Gemini key in ``localStorage`` and send it as
``X-Gemini-Key`` on every upload. That made the browser the source of truth:
a stale key in one browser silently overrode a perfectly good ``.env`` (and
survived every server restart), which is exactly how a job failed with
``API_KEY_REQUIRED`` while ``.env`` was valid.

This module stores the chosen provider/keys on the server (``.runtime/
models.json``, owner-readable, gitignored) and applies them to the process
environment, so every job — and every CLI run — uses the same model without a
browser key. The file is authoritative when present; ``.env`` is still the
fallback when it is not.

Nothing here talks to a provider. ``llm_backend`` does that; this module only
decides which environment variables that code sees.
"""
from __future__ import annotations

import json
import os
import stat
import tempfile
import threading
import time
from typing import Any, Dict, Optional

import providers

MANAGED_ENV = (
    "LLM_PROVIDER", "LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY",
    "LLM_TIMEOUT", "GEMINI_API_KEY", "GEMINI_MODEL",
    "GEMINI_FALLBACK_MODELS", "VISION_PROVIDER", "MODEL_CONFIG_ENV",
)

VISION_CHOICES = ("auto", "gemini", "provider")

_LOCK = threading.RLock()
_ORIGINAL: Dict[str, Optional[str]] = {}
_INSTALLED = False
_CACHE: Dict[str, Any] = {"mtime": None, "data": {}}


def config_path() -> str:
    raw = (os.environ.get("MODEL_CONFIG_FILE") or "").strip()
    if raw:
        return os.path.abspath(os.path.expanduser(raw))
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        ".runtime", "models.json")


def _empty() -> dict:
    return {"version": 1, "provider": "", "base_url": "", "api_key": "",
            "model": "", "gemini_key": "", "gemini_model": "", "vision": "auto",
            "updated_at": None}


def load() -> dict:
    """The saved settings, or ``{}`` when the file is absent/unreadable."""
    path = config_path()
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        with _LOCK:
            _CACHE.update({"mtime": None, "data": {}})
        return {}
    with _LOCK:
        if _CACHE["mtime"] == mtime:
            return dict(_CACHE["data"])
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f) or {}
        data = _empty()
        if isinstance(raw, dict):
            for key in data:
                if key in raw and raw[key] is not None:
                    data[key] = raw[key]
        for key in ("provider", "base_url", "api_key", "model", "gemini_key",
                    "gemini_model", "vision"):
            data[key] = str(data.get(key) or "").strip()
        data["provider"] = data["provider"].lower()
        if data["vision"] not in VISION_CHOICES:
            data["vision"] = "auto"
    except Exception:
        data = {}
    with _LOCK:
        _CACHE.update({"mtime": mtime, "data": dict(data)})
    return data


def save(settings: dict) -> dict:
    """Merge ``settings`` into the saved file and apply it immediately."""
    with _LOCK:
        data = load() or _empty()
        for key, value in settings.items():
            if key in data:
                data[key] = "" if value is None else str(value).strip()
        data["provider"] = data["provider"].lower()
        if data["vision"] not in VISION_CHOICES:
            data["vision"] = "auto"
        data["updated_at"] = time.time()
        path = config_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".models-", dir=os.path.dirname(path))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.write("\n")
            try:
                os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)  # 0600: it holds keys
            except OSError:
                pass
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        _CACHE.update({"mtime": os.path.getmtime(path), "data": dict(data)})
        apply_to_env(os.environ, data)
        return data


def delete() -> None:
    """Forget the saved settings and restore whatever ``.env`` provided."""
    with _LOCK:
        try:
            os.remove(config_path())
        except OSError:
            pass
        _CACHE.update({"mtime": None, "data": {}})
        restore_env(os.environ)


def _snapshot(env) -> None:
    for name in MANAGED_ENV:
        _ORIGINAL[name] = env.get(name)


def install(env=None) -> None:
    """Call once at startup, after ``load_dotenv``: remember the ``.env``
    values and apply the saved settings on top of them."""
    global _INSTALLED
    env = os.environ if env is None else env
    with _LOCK:
        if not _INSTALLED:
            _snapshot(env)
            _INSTALLED = True
        apply_to_env(env)


def apply_pending(env=None) -> None:
    """For ``main.py``: apply the settings only when the parent (the server)
    has not already done so. A server-spawned job inherits the final env —
    including a per-request ``X-Gemini-Key`` — and must not overwrite it."""
    env = os.environ if env is None else env
    if str(env.get("MODEL_CONFIG_ENV") or "") == "1":
        return
    install(env)


def restore_env(env=None) -> None:
    env = os.environ if env is None else env
    for name, value in _ORIGINAL.items():
        if value is None:
            env.pop(name, None)
        else:
            env[name] = value
    env["MODEL_CONFIG_ENV"] = "1"


def apply_to_env(env=None, settings: Optional[dict] = None) -> None:
    """Write the effective model settings into ``env`` (``os.environ`` by
    default). A missing/blank provider leaves the environment untouched, so an
    install that never opened Settings keeps behaving exactly like ``.env``."""
    env = os.environ if env is None else env
    data = load() if settings is None else settings
    pid = str(data.get("provider") or "").strip().lower()
    if not pid:
        return
    preset = providers.get(pid)
    kind = preset["kind"]

    # ---- text / clip-selection provider --------------------------------
    if kind == "gemini":
        env["LLM_PROVIDER"] = "gemini"
        env.pop("LLM_BASE_URL", None)
        env.pop("LLM_MODEL", None)
        env.pop("LLM_API_KEY", None)
    else:
        env["LLM_PROVIDER"] = ("nvidia" if pid == "nvidia"
                               else "anthropic" if kind == "anthropic"
                               else "openai")
        base_url = (data.get("base_url") or preset.get("base_url") or "").strip()
        model = (data.get("model") or preset.get("default_model") or "").strip()
        if base_url:
            env["LLM_BASE_URL"] = base_url.rstrip("/")
        else:
            env.pop("LLM_BASE_URL", None)
        if model:
            env["LLM_MODEL"] = model
        else:
            env.pop("LLM_MODEL", None)
        key = (data.get("api_key") or "").strip()
        if not key:
            # Keep an existing .env token for this provider instead of wiping it.
            key = (_ORIGINAL.get("LLM_API_KEY")
                   or env.get("LLM_API_KEY")
                   or (_ORIGINAL.get("NVIDIA_API_KEY") if pid == "nvidia" else "")
                   or "").strip()
        if key:
            env["LLM_API_KEY"] = key
        else:
            env.pop("LLM_API_KEY", None)

    # ---- Gemini: frame analysis / extras --------------------------------
    gemini_key = (data.get("gemini_key") or "").strip()
    if not gemini_key and kind == "gemini":
        gemini_key = (data.get("api_key") or "").strip()
    if not gemini_key:
        gemini_key = (_ORIGINAL.get("GEMINI_API_KEY")
                      or env.get("GEMINI_API_KEY") or "").strip()
    if gemini_key:
        env["GEMINI_API_KEY"] = gemini_key
    else:
        env.pop("GEMINI_API_KEY", None)

    gemini_model = (data.get("gemini_model") or "").strip()
    if not gemini_model:
        gemini_model = (_ORIGINAL.get("GEMINI_MODEL")
                        or env.get("GEMINI_MODEL") or "").strip()
    if gemini_model:
        env["GEMINI_MODEL"] = gemini_model
    else:
        env.pop("GEMINI_MODEL", None)

    # ---- vision preference ---------------------------------------------
    env["VISION_PROVIDER"] = data.get("vision") or "auto"
    env["MODEL_CONFIG_ENV"] = "1"


# --------------------------------------------------------------------------
# Read helpers (used by the API and the dashboard)
# --------------------------------------------------------------------------

def _mask(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    if len(value) <= 6:
        return "•" * len(value)
    return f"{value[:4]}…{value[-4:]}"


def saved_gemini_key() -> str:
    """Only the key stored through Settings (never ``.env``)."""
    data = load()
    key = (data.get("gemini_key") or "").strip()
    if not key and providers.kind(data.get("provider")) == "gemini":
        key = (data.get("api_key") or "").strip()
    return key


def gemini_key() -> str:
    """The key a job should use: saved setting, else ``.env``/environment."""
    return (saved_gemini_key()
            or os.environ.get("GEMINI_API_KEY", "") or "").strip()


def gemini_model() -> str:
    data = load()
    return ((data.get("gemini_model") or "").strip()
            or os.environ.get("GEMINI_MODEL", "").strip()
            or "gemini-flash-lite-latest")


def effective_provider() -> str:
    """The provider id the pipeline will actually use."""
    data = load()
    pid = (data.get("provider") or "").strip().lower()
    if pid:
        return pid
    env_provider = (os.environ.get("LLM_PROVIDER") or "").strip().lower()
    if env_provider in ("nvidia", "nim"):
        return "nvidia"
    if env_provider in ("anthropic",):
        return "anthropic"
    if env_provider == "gemini":
        return "gemini"
    base = (os.environ.get("LLM_BASE_URL") or "").strip()
    if base:
        return providers.match_base_url(base) or "custom"
    if (os.environ.get("NVIDIA_API_KEY") or "").strip():
        return "nvidia"
    return "gemini"


def _provider_key(pid: str, data: dict, base_url: str) -> tuple:
    """(key, source) for the given provider without exposing the key."""
    kind = providers.kind(pid)
    if kind == "gemini":
        saved = (data.get("api_key") or "").strip() if data.get("provider") == "gemini" else ""
        if saved:
            return saved, "server"
        env_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
        return (env_key, "env") if env_key else ("", "none")
    saved = (data.get("api_key") or "").strip()
    if saved and data.get("provider") == pid:
        return saved, "server"
    env_key = (os.environ.get("LLM_API_KEY") or "").strip()
    if not env_key and pid == "nvidia":
        env_key = (os.environ.get("NVIDIA_API_KEY") or "").strip()
    if env_key:
        return env_key, "env"
    if not providers.get(pid).get("needs_key", True):
        return "ollama", "none"
    return "", "none"


def public(include_presets: bool = True) -> dict:
    """Everything the dashboard needs to render the model card, with keys
    masked. Never returns a full secret."""
    data = load()
    saved_provider = (data.get("provider") or "").strip().lower()
    pid = effective_provider()
    preset = providers.get(pid)

    base_url = ""
    model = ""
    if saved_provider:
        base_url = (data.get("base_url") or preset.get("base_url") or "").strip()
        model = (data.get("model") or preset.get("default_model") or "").strip()
    else:
        base_url = (os.environ.get("LLM_BASE_URL") or "").strip()
        if providers.kind(pid) == "gemini":
            model = gemini_model()
        else:
            model = (os.environ.get("LLM_MODEL") or "").strip() or preset.get("default_model", "")
        if pid == "nvidia" and not base_url:
            base_url = os.environ.get("NVIDIA_BASE_URL", "").strip() or preset["base_url"]

    key, key_source = _provider_key(pid, data, base_url)
    gemini_saved = saved_gemini_key()
    gemini_env = (os.environ.get("GEMINI_API_KEY") or "").strip()
    gemini_source = "server" if gemini_saved else ("env" if gemini_env else "none")

    configured = bool(key) if providers.kind(pid) == "gemini" else \
        bool(base_url) and (bool(key) or not preset.get("needs_key", True))

    result = {
        "source": "server" if saved_provider else ("env" if (base_url or gemini_source == "env") else "none"),
        "provider": pid,
        "providerLabel": preset["label"],
        "kind": preset["kind"],
        "baseUrl": base_url,
        "model": model,
        "configured": configured,
        "hasApiKey": bool(key),
        "apiKeyMasked": _mask(key),
        "apiKeySource": key_source,
        "gemini": {
            "hasKey": bool(gemini_saved or gemini_env),
            "source": gemini_source,
            "masked": _mask(gemini_saved or gemini_env),
            "model": gemini_model(),
        },
        "vision": (data.get("vision") if saved_provider else
                   (os.environ.get("VISION_PROVIDER") or "auto")) or "auto",
        "saved": {
            "provider": saved_provider,
            "base_url": (data.get("base_url") or ""),
            "model": (data.get("model") or ""),
            "gemini_model": (data.get("gemini_model") or ""),
            "has_api_key": bool((data.get("api_key") or "").strip()),
            "has_gemini_key": bool(gemini_saved),
            "vision": data.get("vision") or "auto",
        },
        "updatedAt": data.get("updated_at"),
    }
    if include_presets:
        result["presets"] = providers.public_list()
        result["visionChoices"] = list(VISION_CHOICES)
    return result


def resolve_for_request(provider_id: Optional[str] = None,
                        base_url: Optional[str] = None,
                        api_key: Optional[str] = None) -> dict:
    """Provider/base/key/model for a test/list call, falling back to the saved
    settings or the environment when the request leaves a field out."""
    data = load()
    pid = (provider_id or data.get("provider") or effective_provider()).strip().lower()
    if not providers.is_known(pid):
        pid = "custom"
    preset = providers.get(pid)
    base = (base_url or "").strip().rstrip("/")
    if not base:
        if data.get("provider") == pid and data.get("base_url"):
            base = data["base_url"].rstrip("/")
        elif pid == effective_provider():
            base = (os.environ.get("LLM_BASE_URL") or "").strip().rstrip("/")
        if not base:
            base = (preset.get("base_url") or "").rstrip("/")
    model = ""
    if data.get("provider") == pid:
        model = (data.get("model") or "").strip()
    if not model and pid == effective_provider():
        model = (os.environ.get("LLM_MODEL") or "").strip()
    if not model:
        model = preset.get("default_model") or ""
    if api_key is None:
        key, _ = _provider_key(pid, data, base)
    else:
        key = api_key.strip()
    return {"provider": pid, "kind": preset["kind"], "base_url": base,
            "api_key": key, "model": model}
