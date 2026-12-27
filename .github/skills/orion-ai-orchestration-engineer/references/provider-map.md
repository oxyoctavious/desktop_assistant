# O.R.I.O.N Provider Map

## Existing Providers

| Provider | Implementation | Config | Status |
|---|---|---|---|
| Ollama | `luna/brain.py` + OpenAI Python client | `OLLAMA_BASE_URL`, `LUNA_MODEL`, `LUNA_PROVIDER=ollama/auto` | Implemented |
| Hugging Face Router | `luna/brain.py` | `HF_TOKEN`, `HUGGINGFACEHUB_API_TOKEN`, `HF_BASE_URL`, `LUNA_PROVIDER=huggingface/hf` | Implemented |
| Gemini | OpenAI-compatible endpoint | `GEMINI_API_KEY`, `LUNA_PROVIDER=gemini` | Implemented |
| OpenAI | OpenAI Python client | `OPENAI_API_KEY`, `LUNA_PROVIDER=openai` | Implemented |
| Offline | Local response fallback | `LUNA_PROVIDER=none/unsupported selection or no credentials` | Implemented |

## Providers Planned for Future Orchestration

| Provider | Config intent | Integration note |
|---|---|---|
| NVIDIA NIM | API key/base URL environment variables | Verify endpoint, model IDs, tools, vision, usage fields |
| Groq | `GROQ_API_KEY` and base URL | Verify tool support and OpenAI compatibility |

## Current Model Resolution

`LunaBrain.resolve_provider()` provides exactly one provider/model result:

```text
(provider, model, api_key, base_url)
```

Existing `auto` mode:

1. Ollama when reachable
2. Hugging Face when configured
3. Gemini when configured
4. OpenAI only with `prefer_online=True`
5. Offline if none is available

This is selection logic, not provider retry or fallback.

## Existing Default Models

- Ollama: `llama3.2:3b`
- Hugging Face: `Qwen/Qwen2.5-7B-Instruct`
- Gemini: `gemini-2.5-flash-lite`
- OpenAI: `gpt-4o-mini`

Ollama auto-selection may prefer:

1. `qwen2.5:14b`
2. `llama3.1:8b`
3. `qwen2.5:7b`
4. `mistral:7b`
5. `mistral`
6. `llama3.2:latest`
7. `llama3.2:3b`

## Capability Gaps

- No model registry
- No task classifier
- No cost ledger or budget
- No provider retry/fallback
- No provider health dashboard
- No privacy routing engine
- No NVIDIA NIM adapter
- No Groq adapter
- No streaming contract
- No provider-neutral token usage model beyond basic prompt/completion counts

## Required Metadata for Each Future Registry Entry

- Stable alias
- Provider
- Provider model ID
- Enabled
- Context limit
- Output limit
- Tool calling
- Vision
- Reasoning mode
- Local/cloud classification
- Quality tier
- Speed tier
- Input cost
- Output cost
