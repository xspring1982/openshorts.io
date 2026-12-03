# AI model providers

OpenShorts no longer requires Google Gemini. The moment picker — the model that
reads the timestamped transcript and chooses which moments become clips — can
run on any OpenAI-compatible endpoint, on Anthropic's native Messages API, or on
Gemini itself. A self-hosted install can therefore run entirely on a local
model, on a provider the operator already pays for, or on a mix: text on one
provider and frame analysis on another.

This document covers what changed, how a provider is chosen, how to configure
one from the dashboard or from `.env`, and how to keep the keys safe.

## 1. What the model actually does

| Stage | What it does | Which backend |
|---|---|---|
| **Moment selection** | Reads the transcript and scene list, returns the strongest 3–15 segments | `llm_backend.py` — Gemini, Anthropic, or any OpenAI-compatible endpoint |
| **Hooks / titles / descriptions** | Writes the short text that can be burned into a clip or published with it | `llm_backend.py` (same provider) |
| **Layout pick** (optional) | Looks at sampled frames and decides which reframing layout suits the shot | `vision_backend.py` |
| **Screencast layout** (optional) | Detects a screen recording and picks the framing | `vision_backend.py` |
| **Burned-subtitle trim** (optional) | Finds existing on-screen text so a second caption layer is not stacked on it | `vision_backend.py` |
| **Silent-video clipping** (optional) | Watches a video with no usable speech and finds visual moments | Gemini only |

Everything except the last row is optional. When no vision model is available,
those stages return "no answer" and the render continues exactly as it would
have without them. Silent videos are the one feature that still needs Gemini,
because the model has to inspect moving frames rather than stills.

Speech transcription (faster-whisper), scene detection, reframing, subtitles and
rendering are local and do not call a model provider at all.

## 2. How the provider is chosen

There are three sources, in this order:

1. **Settings → AI model** (server-side, `.runtime/models.json`). When a provider
   has been saved here, it is authoritative — including its base URL, model and
   key — for every job and every CLI run.
2. **`.env` / process environment**. Used when nothing is saved in Settings.
   `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`,
   `NVIDIA_API_KEY`/`NVIDIA_MODEL`/`NVIDIA_BASE_URL` and the `GEMINI_*`
   variables all keep working.
3. **Per-request browser key** (`X-Gemini-Key`). Still accepted for backwards
   compatibility, but it is now the weakest source: a key saved in Settings
   beats it, and it is never written to disk by the server.

For Gemini specifically, a key saved in Settings beats the browser header;
`/api/process` no longer deletes `GEMINI_API_KEY` from the job environment, so a
valid `.env` key can no longer be erased by a stale browser key. This was the
cause of the old `API_KEY_REQUIRED` failures where `.env` was demonstrably valid.

`main.py` applies the saved settings only when the parent server has not already
done so (`MODEL_CONFIG_ENV=1`). A server-spawned job therefore inherits exactly
the environment the request resolved, including a per-request key, instead of
overwriting it with a second read of the config file.

## 3. Configuring from the dashboard (self-hosted)

Open **Settings → AI model**. The card has three parts:

1. **Provider grid** — pick a preset (Gemini, OpenAI, Anthropic, OpenRouter,
   Groq, DeepSeek, xAI, Mistral, Together, Fireworks, NVIDIA NIM, Ollama,
   LM Studio, or Custom). Choosing one fills the base URL and a default model.
2. **Connection** — base URL, API key and model id. All three stay editable, so
   any endpoint that speaks the OpenAI chat-completions API works even if it is
   not in the preset list. **Fetch models** lists what the endpoint advertises;
   **Test connection** sends a tiny prompt and reports latency.
3. **Advanced → Vision** — where the optional frame stages should run:
   - `auto` (default): Gemini when a Gemini key exists, otherwise the selected
     chat provider.
   - `gemini`: Gemini only.
   - `provider`: the selected chat provider; use a vision-capable model
     (GPT-4.1, Claude, Qwen-VL, Llama 3.2 Vision…).

Keys are shown masked (`AQ.A…c123`) with a badge saying whether they came from
the server, from `.env`, or are missing. Leaving a key field blank keeps the
saved key. The **Reset** button removes the config file and returns the install
to `.env` behaviour — it does not touch `.env` itself.

The card is only rendered on self-hosted installs. A billing-enabled (cloud)
deployment uses its managed model and the API returns `403` for these endpoints.

### Local models

Ollama and LM Studio need no API key. When the backend runs in Docker, use the
host address rather than `localhost`:

```text
provider   ollama
base URL   http://host.docker.internal:11434/v1
model      llama3.1:8b
```

On Linux, add `extra_hosts: ["host.docker.internal:host-gateway"]` to the
backend service in `docker-compose.yml` if that hostname is not already
available. With LM Studio use port `1234`.

## 4. Configuring from `.env` (no dashboard)

Set the provider once and restart the backend:

```bash
# Any OpenAI-compatible endpoint
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=gsk_...
LLM_MODEL=llama-3.3-70b-versatile

# NVIDIA NIM shorthand
LLM_PROVIDER=nvidia
NVIDIA_API_KEY=nvapi-...
LLM_MODEL=meta/llama-3.3-70b-instruct

# Anthropic (native Messages API)
LLM_PROVIDER=anthropic
LLM_API_KEY=sk-ant-...
LLM_MODEL=claude-sonnet-4-5

# Gemini (the default)
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-flash-lite-latest
```

`LLM_BASE_URL` takes precedence over a preset's base URL. A bare `LLM_BASE_URL`
with no `LLM_PROVIDER` is treated as an OpenAI-compatible endpoint and matched
to a known preset when possible, otherwise `custom`.

Verify the wiring before starting a long job:

```bash
docker compose exec backend python -m llm_backend --models
docker compose exec backend python -m llm_backend --test
```

`--models` prints the endpoint's model ids; `--test` sends one short completion
and prints the resolved provider, base URL, model and latency.

## 5. Presets

| id | Label | Default base URL | Default model | Key required |
|---|---|---|---|---|
| `gemini` | Google Gemini | Google native API | `gemini-flash-lite-latest` | yes |
| `openai` | OpenAI | `https://api.openai.com/v1` | `gpt-4.1-mini` | yes |
| `anthropic` | Anthropic | `https://api.anthropic.com` | `claude-sonnet-4-5` | yes |
| `openrouter` | OpenRouter | `https://openrouter.ai/api/v1` | `google/gemini-2.5-flash` | yes |
| `groq` | Groq | `https://api.groq.com/openai/v1` | `llama-3.3-70b-versatile` | yes |
| `deepseek` | DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` | yes |
| `xai` | xAI (Grok) | `https://api.x.ai/v1` | `grok-4-fast` | yes |
| `mistral` | Mistral | `https://api.mistral.ai/v1` | `mistral-large-latest` | yes |
| `together` | Together AI | `https://api.together.xyz/v1` | `meta-llama/Llama-3.3-70B-Instruct-Turbo` | yes |
| `fireworks` | Fireworks AI | `https://api.fireworks.ai/inference/v1` | `accounts/fireworks/models/llama-v3p3-70b-instruct` | yes |
| `nvidia` | NVIDIA NIM | `https://integrate.api.nvidia.com/v1` | `meta/llama-3.3-70b-instruct` | yes |
| `ollama` | Ollama (local) | `http://localhost:11434/v1` | `llama3.1:8b` | no |
| `lmstudio` | LM Studio (local) | `http://localhost:1234/v1` | `local-model` | no |
| `custom` | Custom endpoint | — | — | no |

Presets are a convenience only. The request path is always the same:
`POST {base_url}/chat/completions` for OpenAI-compatible providers and
`POST {base_url}/v1/messages` for Anthropic. A model without vision support
still works for clip selection; only the optional frame stages degrade.

## 6. HTTP API

These endpoints are available only when billing is disabled (self-hosted).

### `GET /api/models`

Returns the effective, masked configuration plus the preset list. A saved key is
never returned in full.

```json
{
  "source": "server",
  "provider": "groq",
  "providerLabel": "Groq",
  "kind": "openai",
  "baseUrl": "https://api.groq.com/openai/v1",
  "model": "llama-3.3-70b-versatile",
  "configured": true,
  "hasApiKey": true,
  "apiKeyMasked": "gsk_…a1b2",
  "apiKeySource": "server",
  "gemini": { "hasKey": false, "source": "none", "masked": "", "model": "gemini-flash-lite-latest" },
  "vision": "auto",
  "saved": { "...": "..." },
  "presets": [ "..." ],
  "visionChoices": ["auto", "gemini", "provider"]
}
```

### `POST /api/models`

Saves a partial patch and applies it immediately to the server and to every
child job. Send only the fields that changed. Secrets are optional: a blank or
masked value keeps the saved key; `clear_api_key` / `clear_gemini_key` remove it.

```bash
curl -X POST http://localhost:8000/api/models \
  -H 'Content-Type: application/json' \
  -d '{
    "provider": "openai",
    "base_url": "https://api.openai.com/v1",
    "model": "gpt-4.1-mini",
    "api_key": "sk-...",
    "gemini_key": "AQ...",
    "gemini_model": "gemini-flash-lite-latest",
    "vision": "auto"
  }'
```

`{"reset": true}` deletes the saved file and restores `.env` behaviour.

### `POST /api/models/test`

Sends a minimal completion with the given (or saved) connection. Body:
`provider`, `base_url`, `model`, `api_key` — all optional. Returns the provider,
model, latency and the model's reply, or a readable error.

### `POST /api/models/list`

Lists model ids from the endpoint with the same optional body. The dashboard
uses it for the **Fetch models** button; it also works directly:

```bash
curl -X POST http://localhost:8000/api/models/list \
  -H 'Content-Type: application/json' \
  -d '{"provider":"nvidia"}'
```

## 7. Storage and security

- Settings live in `.runtime/models.json` (override with
  `MODEL_CONFIG_FILE`). The file is written atomically with mode `0600`, and
  `.runtime/` is gitignored.
- `public()` masks every key. The full key is only used server-side to build the
  child-job environment.
- These endpoints have no account layer on self-hosted installs. If the
  dashboard is exposed to the internet, put it behind your own authentication or
  restrict it to a private network; anyone who can reach the backend can change
  the model and the key while the container runs.
- Prefer environment variables or Docker secrets over the dashboard on a shared
  host. Rotate a key from the provider console and use **Reset** (or clear the
  field) to remove the old one.
- `LLM_API_KEY` and `GEMINI_API_KEY` are passed to child processes. Do not log
  them; the backend only logs the provider, base URL and model.

## 8. Failure handling

Transient provider failures are retried before a job is failed: `503`,
`SSL`, `UNEXPECTED_EOF`, `EOF occurred`, `Connection reset`,
`ConnectionReset`, `ServerDisconnected`, `ProtocolError`, `ConnectTimeout` and
temporary DNS failures (`NameResolutionError`, `getaddrinfo`, `EAI_AGAIN`).
The retry budget is shared by Gemini and the other providers
(`GEMINI_MAX_ATTEMPTS`, default 8). When the primary model keeps failing,
`GEMINI_FALLBACK_MODELS` can name a comma-separated list of alternatives;
`none` disables the fallback.

| Symptom | Likely cause | Fix |
|---|---|---|
| `API_KEY_REQUIRED` | No key in Settings and none in `.env` | Add one in Settings → AI model, or set `GEMINI_API_KEY` / `LLM_API_KEY` |
| `400 configuration_error` names a variable | Endpoint set without its key | Set the named variable or save the key in Settings |
| `401` / `403` from the provider | Revoked or wrong key, or the model is not enabled for that key | Test connection, check the provider console |
| `404` on chat completions | Base URL missing `/v1`, or the model id is wrong | Use the preset URL or **Fetch models** |
| Connection refused on `localhost:11434` from Docker | Container cannot reach the host loopback | Use `host.docker.internal` and `extra_hosts` |
| Frame stages silently skipped | No vision model available, or the selected model is text-only | Set a Gemini key or choose `vision: provider` with a multimodal model |
| Silent video fails with a Gemini message | Silent-video clipping is Gemini-only | Add `GEMINI_API_KEY` or accept that this feature is unavailable |

## 9. Migrating from browser-stored keys

Older builds stored the Gemini key in `localStorage` under `gemini_key` and sent
it as `X-Gemini-Key`. That still works, but it is no longer required:

1. Open **Settings → AI model**, choose the provider and paste the key.
2. Save. The key now lives on the server and is used by every browser and every
   job.
3. Clear the old browser entry if you want (DevTools → Application →
   Local Storage → delete `gemini_key`), or leave it; a server-saved key wins.

Removing the browser key is recommended on shared machines: `localStorage` is
readable by any script on the origin, while the settings file is `0600` on the
server.
