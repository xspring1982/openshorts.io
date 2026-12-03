"""Text-only LLM backend: any OpenAI-compatible server, Anthropic, or Gemini.

Ollama, LM Studio, vLLM, llama.cpp's server, LocalAI, OpenRouter, OpenAI,
Groq, DeepSeek, xAI, Mistral, Together, Fireworks and NVIDIA NIM all speak
``POST {base}/chat/completions``. Anthropic has its own Messages API and is
handled natively. When any of them is configured, the transcript scoring and
detail passes in ``main.get_viral_clips`` go there instead of Gemini, so a
self-hosted install can choose its own model.

What stays on Gemini by default, because it needs a model that can look at
frames or a video file: the layout picker (``layout_picker.py``), the on-screen
content detector (``screencast_layout.py``), the burned-subtitle band detector
(``burned_subtitles.py``) and the silent-video path
(``main.get_visual_clips``). The first three now route through
``vision_backend`` and work with any vision-capable provider; the silent-video
path still requires Gemini. Without a usable provider those extras degrade the
way they already did: "none"/no band, or a clear job error.

Structured output: the prompts already spell out the exact JSON shape, so a
plain ``json_object`` mode is enough for most models. The request first asks
for ``json_schema`` (Ollama, vLLM, llama.cpp and LM Studio enforce it); a
server that rejects that field gets the same request again with
``json_object``, then with no ``response_format`` at all. Whatever comes back
is validated with the same pydantic model Gemini's ``response_schema`` uses,
so ``main.py`` sees one shape regardless of provider.
"""
from __future__ import annotations

import base64
import json
import os
from typing import Iterable, Optional, Tuple, Type

import httpx
from pydantic import BaseModel

DEFAULT_MODEL = "llama3.1:8b"
DEFAULT_TIMEOUT = 600.0  # local models on CPU are slow; a scoring batch can take minutes

# NVIDIA NIM (build.nvidia.com) speaks the same OpenAI-compatible API, so it
# needs a preset rather than a new code path: LLM_PROVIDER=nvidia (or just an
# NVIDIA_API_KEY in the environment) points LLM_BASE_URL at it.
NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
NVIDIA_DEFAULT_MODEL = "meta/llama-3.3-70b-instruct"

ANTHROPIC_BASE_URL = "https://api.anthropic.com"
ANTHROPIC_DEFAULT_MODEL = "claude-sonnet-4-5"
ANTHROPIC_VERSION = "2023-06-01"

OPENAI_KINDS = ("openai", "ollama", "local", "openai-compatible", "nvidia", "nim",
                "openrouter", "groq", "deepseek", "xai", "mistral", "together",
                "fireworks", "lmstudio", "custom")


def _explicit_provider() -> str:
    return (os.environ.get("LLM_PROVIDER") or "").strip().lower()


def provider() -> str:
    """``"openai"``, ``"anthropic"`` or ``"gemini"`` for the text pipeline."""
    explicit = _explicit_provider()
    if explicit == "anthropic":
        return "anthropic"
    if explicit in OPENAI_KINDS:
        return "openai"
    if explicit == "gemini":
        return "gemini"
    return "openai" if base_url() else "gemini"


def provider_id() -> str:
    """A display/provider id (``openrouter``, ``nvidia``, ``custom``...)."""
    import providers as _providers

    explicit = _explicit_provider()
    if explicit in _providers.PROVIDERS:
        return explicit
    if explicit in ("nim",):
        return "nvidia"
    if explicit in ("local", "openai-compatible"):
        return "custom"
    if provider() == "anthropic":
        return "anthropic"
    if provider() == "openai":
        return _providers.match_base_url(base_url()) or "custom"
    return "gemini"


def _is_nvidia() -> bool:
    return (_explicit_provider() in ("nvidia", "nim")
            or bool((os.environ.get("NVIDIA_API_KEY") or "").strip()))


def base_url() -> str:
    url = (os.environ.get("LLM_BASE_URL") or "").strip().rstrip("/")
    if url:
        return url
    if _explicit_provider() == "anthropic":
        return (os.environ.get("ANTHROPIC_BASE_URL") or "").strip().rstrip("/") or ANTHROPIC_BASE_URL
    # No explicit URL: a NVIDIA key/provider is enough to mean NIM. NVIDIA_BASE_URL
    # lets someone point the NIM preset at a proxy without renaming everything.
    if _is_nvidia():
        return (os.environ.get("NVIDIA_BASE_URL") or "").strip().rstrip("/") or NVIDIA_BASE_URL
    return ""


def model_name() -> str:
    model = (os.environ.get("LLM_MODEL") or "").strip()
    if model:
        return model
    if provider() == "anthropic":
        return (os.environ.get("ANTHROPIC_MODEL") or "").strip() or ANTHROPIC_DEFAULT_MODEL
    if _is_nvidia():
        return (os.environ.get("NVIDIA_MODEL") or "").strip() or NVIDIA_DEFAULT_MODEL
    return DEFAULT_MODEL


def _configured_key() -> str:
    return ((os.environ.get("LLM_API_KEY") or "").strip()
            or (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
            or (os.environ.get("NVIDIA_API_KEY") or "").strip())


def configuration_error() -> Optional[str]:
    """Why the configured endpoint cannot be used, or ``None`` when it can.

    A local Ollama needs no token; NVIDIA NIM and Anthropic do. Catching that
    here means the dashboard/job fails before a 20-minute transcription instead
    of on the first chat request.
    """
    if provider() == "gemini" or not base_url():
        return None
    if provider() == "anthropic" and not _configured_key():
        return "Anthropic needs an API key (sk-ant-...). Add one in Settings → AI model."
    if _is_nvidia() and not _configured_key():
        return ("LLM_PROVIDER=nvidia needs NVIDIA_API_KEY (nvapi-...) or "
                "LLM_API_KEY in the environment.")
    return None


def active() -> bool:
    """True when the moment picker should call the configured provider."""
    return (provider() in ("openai", "anthropic") and bool(base_url())
            and configuration_error() is None)


def describe() -> Optional[dict]:
    """What ``/api/config`` tells the dashboard, or ``None`` when inactive.

    Kept to the exact three keys older dashboards read. ``provider`` stays
    ``"openai"`` for every OpenAI-compatible endpoint; ``provider_id()`` is the
    richer name the Settings card uses.
    """
    if not active():
        return None
    return {"provider": "openai" if provider() == "openai" else provider(),
            "model": model_name(), "baseUrl": base_url()}


def _timeout() -> float:
    try:
        return float(os.environ.get("LLM_TIMEOUT") or DEFAULT_TIMEOUT)
    except ValueError:
        return DEFAULT_TIMEOUT


def _max_tokens() -> int:
    # NIM defaults some models to a small max_tokens and silently truncates the
    # clips JSON mid-object; ask for room for the full detail response.
    try:
        return max(256, int(os.environ.get("LLM_MAX_TOKENS") or 4096))
    except ValueError:
        return 4096


def _api_key() -> str:
    """The bearer token for the endpoint; a clear error when one is required."""
    key = _configured_key()
    if key:
        return key
    if provider() == "anthropic":
        raise RuntimeError(configuration_error() or "Anthropic API key is not set.")
    if _is_nvidia():
        raise RuntimeError(configuration_error() or "NVIDIA_API_KEY is not set.")
    # Ollama ignores the key but the OpenAI client convention (and vLLM with
    # --api-key) wants the header present; "ollama" is the documented placeholder.
    return "ollama"


def _headers() -> dict:
    return {"Authorization": f"Bearer {_api_key()}", "Content-Type": "application/json"}


def _client(**kwargs) -> httpx.Client:
    """Factory so tests can swap in ``httpx.MockTransport``."""
    return httpx.Client(timeout=_timeout(), **kwargs)


def _response_formats(schema: Type[BaseModel]):
    name = getattr(schema, "__name__", "response").lower()
    yield {"type": "json_schema",
           "json_schema": {"name": name, "schema": schema.model_json_schema()}}
    yield {"type": "json_object"}
    yield None


def _is_format_rejection(resp: httpx.Response) -> bool:
    if resp.status_code not in (400, 422):
        return False
    body = resp.text.lower()
    return "response_format" in body or "json_schema" in body or "json_object" in body \
        or "format" in body


def _normalise_parts(prompt: str, images: Optional[Iterable] = None,
                     parts: Optional[Iterable] = None) -> list:
    """A provider-neutral content list.

    Each item becomes ``("text", str)`` or ``("image", bytes, mime)``. Callers
    that only have a prompt keep passing a string, so existing code (and the
    OpenAI request shape pinned by the tests) is unchanged.
    """
    out = []
    if parts:
        for item in parts:
            if isinstance(item, str):
                out.append(("text", item))
            elif isinstance(item, dict):
                if item.get("type") == "image":
                    data = item.get("data")
                    mime = item.get("mime") or "image/jpeg"
                else:
                    data = item.get("image") or item.get("jpg")
                    mime = item.get("mime") or "image/jpeg"
                if data:
                    out.append(("image", data, mime))
                elif item.get("text") is not None:
                    out.append(("text", str(item["text"])))
            elif isinstance(item, (bytes, bytearray)):
                out.append(("image", bytes(item), "image/jpeg"))
            elif isinstance(item, tuple) and len(item) >= 2:
                if item[0] == "text":
                    out.append(("text", str(item[1])))
                else:
                    out.append(("image", item[1], item[2] if len(item) > 2 else "image/jpeg"))
    for image in images or []:
        if isinstance(image, (bytes, bytearray)):
            out.append(("image", bytes(image), "image/jpeg"))
    if prompt:
        out.append(("text", prompt))
    return out


def _openai_content(content: list):
    """A string when it is text-only (the shape every server understands),
    otherwise the multimodal parts array."""
    if all(kind == "text" for kind, *_ in content):
        return "\n".join(text for _, text in content)
    out = []
    for item in content:
        if item[0] == "text":
            out.append({"type": "text", "text": item[1]})
        else:
            _, data, mime = item
            b64 = base64.b64encode(data).decode("ascii")
            out.append({"type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"}})
    return out


def _anthropic_content(content: list):
    out = []
    for item in content:
        if item[0] == "text":
            out.append({"type": "text", "text": item[1]})
        else:
            _, data, mime = item
            out.append({"type": "image", "source": {
                "type": "base64", "media_type": mime,
                "data": base64.b64encode(data).decode("ascii")}})
    return out


def _usage_cost(usage: dict, model: str, input_tokens_key="prompt_tokens",
                output_tokens_key="completion_tokens") -> dict:
    usage = usage or {}
    return {
        "input_tokens": int(usage.get(input_tokens_key) or 0),
        "output_tokens": int(usage.get(output_tokens_key) or 0),
        "thinking_tokens": 0,
        "input_cost": 0.0,
        "output_cost": 0.0,
        "total_cost": 0.0,
        "model": model,
        "price_estimated": False,
        "local": True,
    }


def generate_json(prompt: str, schema: Type[BaseModel], model: Optional[str] = None,
                  images: Optional[Iterable] = None,
                  parts: Optional[Iterable] = None,
                  ) -> Tuple[dict, Optional[dict]]:
    """One completion that must come back as JSON matching ``schema``.

    ``images``/``parts`` turn the call multimodal for the frame-based detectors
    (``vision_backend``). The return shape is the same ``(parsed, cost)`` tuple
    ``main._run_gemini_stage`` produces, so the caller never branches on the
    provider. Raises on HTTP errors, empty bodies and schema violations; the
    retry policy lives in the caller, same as for Gemini.
    """
    content = _normalise_parts(prompt, images=images, parts=parts)
    if provider() == "anthropic":
        return _generate_anthropic(content, schema, model)
    return _generate_openai(content, schema, model)


def _generate_openai(content, schema: Type[BaseModel],
                     model: Optional[str]) -> Tuple[dict, Optional[dict]]:
    import gemini_worker  # local import: keeps this module free of the google SDK

    url = f"{base_url()}/chat/completions"
    model = model or model_name()
    messages = [
        {"role": "system", "content": "You answer with a single JSON object and nothing else."},
        {"role": "user", "content": _openai_content(content)},
    ]
    last_rejection: Optional[str] = None
    with _client() as client:
        for fmt in _response_formats(schema):
            body = {"model": model, "messages": messages, "temperature": 0.2,
                    "max_tokens": _max_tokens(), "stream": False}
            if fmt is not None:
                body["response_format"] = fmt
            resp = client.post(url, json=body, headers=_headers())
            if fmt is not None and _is_format_rejection(resp):
                # The server does not know this response_format flavour; the
                # next loop iteration asks for a looser one.
                last_rejection = resp.text[:200]
                continue
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"LLM server {resp.status_code} from {url}: {resp.text[:300]}")
            data = resp.json()
            break
        else:
            raise RuntimeError(
                f"LLM server rejected every response_format variant: {last_rejection}")

    choices = data.get("choices") or []
    text = ""
    if choices:
        msg = choices[0].get("message") or {}
        text = msg.get("content") or ""
        if isinstance(text, list):  # some servers return content parts
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
    parsed = gemini_worker._parse_json_response_text(text)
    # Validate against the same schema Gemini enforces server-side, so a
    # local model that drops a field fails here with a readable error
    # (retried by the caller) instead of deep inside the clip pipeline.
    validated = schema.model_validate(parsed).model_dump()
    return validated, _usage_cost(data.get("usage") or {}, model)


def _anthropic_url() -> str:
    base = base_url().rstrip("/")
    if base.endswith("/v1"):
        return f"{base}/messages"
    return f"{base}/v1/messages"


def _generate_anthropic(content, schema: Type[BaseModel],
                        model: Optional[str]) -> Tuple[dict, Optional[dict]]:
    import gemini_worker

    model = model or model_name()
    body = {
        "model": model,
        "max_tokens": _max_tokens(),
        "temperature": 0.2,
        "system": "You answer with a single JSON object and nothing else.",
        "messages": [{"role": "user", "content": _anthropic_content(content)}],
    }
    headers = {
        "x-api-key": _api_key(),
        "anthropic-version": ANTHROPIC_VERSION,
        "content-type": "application/json",
    }
    url = _anthropic_url()
    with _client() as client:
        resp = client.post(url, json=body, headers=headers)
        if resp.status_code >= 400:
            raise RuntimeError(
                f"Anthropic {resp.status_code} from {url}: {resp.text[:300]}")
        data = resp.json()

    blocks = data.get("content") or []
    text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict))
    parsed = gemini_worker._parse_json_response_text(text)
    validated = schema.model_validate(parsed).model_dump()
    usage = data.get("usage") or {}
    return validated, _usage_cost(usage, model, "input_tokens", "output_tokens")


def list_models(base_url_override: Optional[str] = None,
                api_key: Optional[str] = None,
                provider_override: Optional[str] = None) -> list:
    """Model ids the given/configured endpoint serves.

    Uses ``GET {base}/models`` for OpenAI-compatible servers and Anthropic,
    and Google's ``v1beta/models`` list for Gemini. Raises a readable error the
    dashboard shows inline.
    """
    pid = (provider_override or provider_id()).strip().lower()
    if pid == "gemini":
        return _list_gemini_models(api_key)
    base = (base_url_override or base_url()).rstrip("/")
    if not base:
        raise RuntimeError("No base URL configured.")
    key = (api_key if api_key is not None else _configured_key()) or "ollama"
    if pid == "anthropic" or provider() == "anthropic":
        headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
        url = f"{base}/v1/models" if not base.endswith("/v1") else f"{base}/models"
    else:
        headers = {"Authorization": f"Bearer {key}"}
        url = f"{base}/models"
    with _client() as client:
        resp = client.get(url, headers=headers)
        if resp.status_code >= 400:
            raise RuntimeError(f"{resp.status_code} from {url}: {resp.text[:300]}")
        data = resp.json()
    return [m.get("id") for m in (data.get("data") or []) if m.get("id")]


def _gemini_env_key() -> str:
    return ((os.environ.get("GEMINI_API_KEY") or "").strip()
            or _configured_key())


def _list_gemini_models(api_key: Optional[str] = None) -> list:
    key = (api_key if api_key is not None else _gemini_env_key()).strip()
    if not key:
        raise RuntimeError("A Gemini API key is required to list models.")
    url = "https://generativelanguage.googleapis.com/v1beta/models"
    with _client() as client:
        resp = client.get(url, params={"key": key})
        if resp.status_code >= 400:
            raise RuntimeError(f"{resp.status_code} from Gemini: {resp.text[:300]}")
        data = resp.json()
    names = []
    for item in data.get("models") or []:
        methods = item.get("supportedGenerationMethods") or []
        if methods and "generateContent" not in methods:
            continue
        name = (item.get("name") or "").split("/")[-1]
        if name:
            names.append(name)
    return names


def probe(provider_override: Optional[str] = None,
          base_url_override: Optional[str] = None,
          api_key: Optional[str] = None,
          model: Optional[str] = None) -> dict:
    """One tiny round-trip so Settings can prove the wiring before a job.

    Returns ``{"ok", "provider", "model", "latencyMs", "reply"|"error"}``.
    Never raises: the dashboard renders the error inline.
    """
    import time as _time

    pid = (provider_override or provider_id()).strip().lower()
    started = _time.time()
    try:
        if pid == "gemini":
            key = (api_key if api_key is not None else _gemini_env_key()).strip()
            if not key:
                raise RuntimeError("A Gemini API key is required.")
            name = (model or os.environ.get("GEMINI_MODEL") or "gemini-flash-lite-latest").strip()
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{name}:generateContent"
            body = {"contents": [{"parts": [{"text": "Reply with the single word OK."}]}]}
            with _client() as client:
                resp = client.post(url, params={"key": key}, json=body)
                if resp.status_code >= 400:
                    raise RuntimeError(f"{resp.status_code}: {resp.text[:300]}")
                data = resp.json()
            text = ""
            for cand in data.get("candidates") or []:
                for part in (cand.get("content") or {}).get("parts") or []:
                    text += part.get("text", "")
            return {"ok": True, "provider": pid, "model": name,
                    "latencyMs": int((_time.time() - started) * 1000),
                    "reply": (text or "OK").strip()[:40]}
        if pid == "anthropic":
            key = (api_key if api_key is not None else _configured_key()).strip()
            name = (model or model_name()).strip()
            base = (base_url_override or ANTHROPIC_BASE_URL).rstrip("/")
            url = f"{base}/v1/messages" if not base.endswith("/v1") else f"{base}/messages"
            body = {"model": name, "max_tokens": 16,
                    "messages": [{"role": "user", "content": "Reply with the single word OK."}]}
            headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
            with _client() as client:
                resp = client.post(url, json=body, headers=headers)
                if resp.status_code >= 400:
                    raise RuntimeError(f"{resp.status_code}: {resp.text[:300]}")
                data = resp.json()
            text = "".join(b.get("text", "") for b in data.get("content") or []
                           if isinstance(b, dict))
            return {"ok": True, "provider": pid, "model": name,
                    "latencyMs": int((_time.time() - started) * 1000),
                    "reply": (text or "OK").strip()[:40]}

        # OpenAI-compatible: use the same generate_json path the pipeline uses.
        base = (base_url_override or base_url()).rstrip("/")
        if not base:
            raise RuntimeError("No base URL configured.")
        key = (api_key if api_key is not None else _configured_key()) or "ollama"
        name = (model or model_name()).strip()

        class Ping(BaseModel):
            ok: bool
            reply: str

        old = {k: os.environ.get(k) for k in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "LLM_PROVIDER")}
        try:
            os.environ["LLM_BASE_URL"] = base
            os.environ["LLM_API_KEY"] = key
            os.environ["LLM_MODEL"] = name
            os.environ.setdefault("LLM_PROVIDER", "openai")
            parsed, _cost = generate_json(
                'Reply with exactly {"ok": true, "reply": "OK"}', Ping, model=name)
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        return {"ok": True, "provider": pid, "model": name,
                "latencyMs": int((_time.time() - started) * 1000),
                "reply": str(parsed.get("reply") or "OK")[:40]}
    except Exception as e:
        return {"ok": False, "provider": pid,
                "model": model or (model_name() if pid != "gemini" else ""),
                "latencyMs": int((_time.time() - started) * 1000),
                "error": f"{type(e).__name__}: {e}"[:400]}


def _main(argv=None) -> int:
    """``python -m llm_backend [--models] [--test]``: check the wiring first.

    Prints where the picker would go and optionally lists the endpoint's
    models / runs one schema-enforced round-trip, so a bad base URL, key or
    model name surfaces here instead of 20 minutes into a job.
    """
    import argparse

    from dotenv import load_dotenv
    load_dotenv()  # the CLI runs as `python -m llm_backend`, outside app.py
    try:
        import model_config
        model_config.apply_pending()
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="Probe the configured LLM backend.")
    parser.add_argument("--models", action="store_true", help="list models")
    parser.add_argument("--test", action="store_true", help="one tiny JSON round-trip")
    args = parser.parse_args(argv)

    print(f"provider={provider()} ({provider_id()})  base={base_url() or '(none)'}  model={model_name()}")
    if not base_url() and provider() != "gemini":
        print("No backend: set LLM_BASE_URL, or LLM_PROVIDER=nvidia + NVIDIA_API_KEY.")
        return 2
    try:
        if args.models:
            for name in list_models():
                print(name)
        if args.test:
            result = probe()
            print("probe:", result)
            if not result.get("ok"):
                return 1
    except Exception as e:
        print(f"FAILED: {type(e).__name__}: {e}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
