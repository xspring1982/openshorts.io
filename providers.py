"""Provider catalogue shared by the model settings API, ``llm_backend`` and the
dashboard.

Each entry is a *preset*: a base URL + a sensible default model, so the user
picks a name instead of remembering endpoints. Every OpenAI-compatible entry
is the same code path (``{base}/chat/completions``); ``kind`` only decides
which client ``llm_backend`` uses. Anything not listed here still works through
``custom`` — the fields are always editable in the dashboard.
"""
from __future__ import annotations

from typing import Optional

#: id -> preset. ``needs_key`` False means the endpoint normally runs without
#: a token (Ollama / LM Studio), so the UI must not block on an empty key.
PROVIDERS = {
    "gemini": {
        "label": "Google Gemini",
        "kind": "gemini",
        "base_url": "",
        "default_model": "gemini-flash-lite-latest",
        "fallback_models": "gemini-3-flash-preview",
        "key_hint": "AQ... or AIza...",
        "docs": "https://aistudio.google.com/app/apikey",
        "note": "Native Google API. Also used for frame analysis when no "
                "vision-capable provider is selected.",
        "needs_key": True,
    },
    "openai": {
        "label": "OpenAI",
        "kind": "openai",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4.1-mini",
        "key_hint": "sk-...",
        "docs": "https://platform.openai.com/api-keys",
        "needs_key": True,
    },
    "anthropic": {
        "label": "Anthropic",
        "kind": "anthropic",
        "base_url": "https://api.anthropic.com",
        "default_model": "claude-sonnet-4-5",
        "key_hint": "sk-ant-...",
        "docs": "https://console.anthropic.com/settings/keys",
        "needs_key": True,
    },
    "openrouter": {
        "label": "OpenRouter",
        "kind": "openai",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "google/gemini-2.5-flash",
        "key_hint": "sk-or-...",
        "docs": "https://openrouter.ai/keys",
        "needs_key": True,
    },
    "groq": {
        "label": "Groq",
        "kind": "openai",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
        "key_hint": "gsk_...",
        "docs": "https://console.groq.com/keys",
        "needs_key": True,
    },
    "deepseek": {
        "label": "DeepSeek",
        "kind": "openai",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
        "key_hint": "sk-...",
        "docs": "https://platform.deepseek.com/api_keys",
        "needs_key": True,
    },
    "xai": {
        "label": "xAI (Grok)",
        "kind": "openai",
        "base_url": "https://api.x.ai/v1",
        "default_model": "grok-4-fast",
        "key_hint": "xai-...",
        "docs": "https://console.x.ai/",
        "needs_key": True,
    },
    "mistral": {
        "label": "Mistral",
        "kind": "openai",
        "base_url": "https://api.mistral.ai/v1",
        "default_model": "mistral-large-latest",
        "key_hint": "...",
        "docs": "https://console.mistral.ai/api-keys/",
        "needs_key": True,
    },
    "together": {
        "label": "Together AI",
        "kind": "openai",
        "base_url": "https://api.together.xyz/v1",
        "default_model": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
        "key_hint": "...",
        "docs": "https://api.together.ai/settings/api-keys",
        "needs_key": True,
    },
    "fireworks": {
        "label": "Fireworks AI",
        "kind": "openai",
        "base_url": "https://api.fireworks.ai/inference/v1",
        "default_model": "accounts/fireworks/models/llama-v3p3-70b-instruct",
        "key_hint": "fw_...",
        "docs": "https://fireworks.ai/account/api-keys",
        "needs_key": True,
    },
    "nvidia": {
        "label": "NVIDIA NIM",
        "kind": "openai",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "default_model": "meta/llama-3.3-70b-instruct",
        "key_hint": "nvapi-...",
        "docs": "https://build.nvidia.com/",
        "needs_key": True,
    },
    "ollama": {
        "label": "Ollama (local)",
        "kind": "openai",
        "base_url": "http://localhost:11434/v1",
        "default_model": "llama3.1:8b",
        "key_hint": "not needed",
        "docs": "https://ollama.com/",
        "needs_key": False,
    },
    "lmstudio": {
        "label": "LM Studio (local)",
        "kind": "openai",
        "base_url": "http://localhost:1234/v1",
        "default_model": "local-model",
        "key_hint": "not needed",
        "docs": "https://lmstudio.ai/",
        "needs_key": False,
    },
    "custom": {
        "label": "Custom endpoint",
        "kind": "openai",
        "base_url": "",
        "default_model": "",
        "key_hint": "optional",
        "docs": "",
        "note": "Any server that speaks POST {base}/chat/completions.",
        "needs_key": False,
    },
}

ORDER = ["gemini", "openai", "anthropic", "openrouter", "groq", "deepseek",
         "xai", "mistral", "together", "fireworks", "nvidia", "ollama",
         "lmstudio", "custom"]


def get(provider_id: Optional[str]) -> dict:
    return PROVIDERS.get((provider_id or "").strip().lower()) or PROVIDERS["custom"]


def is_known(provider_id: Optional[str]) -> bool:
    return (provider_id or "").strip().lower() in PROVIDERS


def kind(provider_id: Optional[str]) -> str:
    return get(provider_id)["kind"]


def default_base_url(provider_id: Optional[str]) -> str:
    return get(provider_id)["base_url"]


def default_model(provider_id: Optional[str]) -> str:
    return get(provider_id)["default_model"]


def match_base_url(url: Optional[str]) -> Optional[str]:
    """The preset whose base URL this is (longest prefix wins), else ``None``."""
    value = (url or "").strip().rstrip("/").lower()
    if not value:
        return None
    best, best_len = None, 0
    for pid, preset in PROVIDERS.items():
        base = (preset.get("base_url") or "").rstrip("/").lower()
        if base and (value == base or value.startswith(base + "/")) and len(base) > best_len:
            best, best_len = pid, len(base)
    return best


def public_list() -> list:
    """The catalogue the dashboard renders, in display order."""
    out = []
    for pid in ORDER:
        preset = PROVIDERS[pid]
        out.append({"id": pid, **{k: v for k, v in preset.items() if k != "fallback_models"}})
    return out
