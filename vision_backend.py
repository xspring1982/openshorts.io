"""Frame-based JSON calls for the optional detectors.

``layout_picker``, ``screencast_layout`` and ``burned_subtitles`` all ask the
same question — "look at these frames and answer as JSON" — and used to build
a Gemini client each. This module is the one place that decides which model
sees the frames:

``VISION_PROVIDER``
  ``auto``      Gemini when a Gemini key exists (always multimodal), otherwise
                the configured chat provider. This is the safe default and
                keeps old installs byte-for-byte identical.
  ``gemini``    Gemini only.
  ``provider``  The provider chosen in Settings → AI model. Use it when you
                picked a vision-capable model (GPT-4.1, Claude, Qwen-VL,
                Llama 3.2 Vision, ...) and want the extras on the same key.

Everything here fails closed: the callers already treat an exception as
"keep today's render". Silent-video clipping (``main.get_visual_clips``) still
needs Gemini because it watches a video, not stills.
"""
from __future__ import annotations

import os
from typing import Iterable, Optional, Tuple, Type

from pydantic import BaseModel

import llm_backend

VALID_PREFERENCES = ("auto", "gemini", "provider")


def _preference() -> str:
    value = (os.environ.get("VISION_PROVIDER") or "auto").strip().lower()
    return value if value in VALID_PREFERENCES else "auto"


def gemini_key() -> str:
    return (os.environ.get("GEMINI_API_KEY") or "").strip()


def provider() -> Optional[str]:
    """``"gemini"``, ``"provider"`` or ``None`` when no frames can be read."""
    pref = _preference()
    gemini_ok = bool(gemini_key())
    chat_ok = llm_backend.active()
    if pref == "gemini":
        return "gemini" if gemini_ok else None
    if pref == "provider":
        return "provider" if chat_ok else None
    if gemini_ok:
        return "gemini"
    return "provider" if chat_ok else None


def available() -> bool:
    return provider() is not None


def describe() -> Optional[dict]:
    who = provider()
    if not who:
        return None
    if who == "gemini":
        return {"provider": "gemini", "model": os.environ.get("GEMINI_MODEL") or "gemini-flash-lite-latest"}
    return {"provider": llm_backend.provider_id(), "model": llm_backend.model_name()}


def generate_json(prompt: str, schema: Type[BaseModel],
                  images: Optional[Iterable[bytes]] = None,
                  parts: Optional[Iterable] = None
                  ) -> Tuple[dict, Optional[dict]]:
    """One multimodal, schema-shaped JSON answer.

    ``images`` is a list of JPEG bytes; ``parts`` allows interleaving labels
    with images (``[("text", "Shot 0:"), ("image", jpg, "image/jpeg"), ...]``).
    Raises on any failure; the detectors catch and degrade.
    """
    who = provider()
    if who is None:
        raise RuntimeError("No vision-capable model is configured.")
    if who == "provider":
        return llm_backend.generate_json(prompt, schema, images=images, parts=parts)

    import json

    from google import genai
    from google.genai import types as genai_types

    import gemini_worker

    model_name = os.environ.get("GEMINI_MODEL") or "gemini-flash-lite-latest"
    client = genai.Client(api_key=gemini_key())

    contents = []
    if parts:
        for item in parts:
            if isinstance(item, str):
                contents.append(item)
            elif isinstance(item, dict):
                if item.get("type") == "image" or item.get("data") or item.get("image"):
                    data = item.get("data") or item.get("image")
                    if data:
                        contents.append(genai_types.Part.from_bytes(
                            data=data, mime_type=item.get("mime") or "image/jpeg"))
                elif item.get("text") is not None:
                    contents.append(str(item["text"]))
            elif isinstance(item, (bytes, bytearray)):
                contents.append(genai_types.Part.from_bytes(
                    data=bytes(item), mime_type="image/jpeg"))
            elif isinstance(item, tuple) and len(item) >= 2:
                if item[0] == "text":
                    contents.append(str(item[1]))
                else:
                    contents.append(genai_types.Part.from_bytes(
                        data=item[1], mime_type=item[2] if len(item) > 2 else "image/jpeg"))
    for image in images or []:
        contents.append(genai_types.Part.from_bytes(data=image, mime_type="image/jpeg"))
    if prompt:
        contents.append(prompt)

    response = client.models.generate_content(
        model=model_name,
        contents=contents,
        config=genai_types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=schema,
        ))
    gemini_worker.raise_if_blocked(response)
    parsed = gemini_worker._parse_json_response_text(
        gemini_worker._get_response_text(response))
    return schema.model_validate(parsed).model_dump(), gemini_worker._calculate_cost_analysis(
        response, model_name)
