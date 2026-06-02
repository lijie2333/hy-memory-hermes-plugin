# hy-memory-hermes-plugin

**简体中文** ｜ [English ⤵](#english)

给 **Hermes Agent** 装上跨会话长期记忆 —— 一个把官方 [`hy-memory`](https://pypi.org/project/hy-memory/)（PyPI · MIT）认知记忆 SDK 接进 Hermes 的轻量桥接。**记住一次，随处同行。**

📖 **完整中文安装指南 → [INSTALL.zh-CN.md](INSTALL.zh-CN.md)**

三步装好：

```bash
hermes plugins install lijie2333/hy-memory-hermes-plugin   # 1. 安装桥接
sh ~/.hermes/plugins/hy_memory/setup.sh                    # 2. 建 venv + pip 装官方 SDK
hermes memory setup && hermes gateway restart              # 3. 填密钥 + 重启网关
hermes memory status                                       #    验证：看到 Health OK 即成功
```

> ⚠️ **非官方社区桥接**：与腾讯、`hy-memory` 作者（*alvinfei*）均无隶属关系。SDK 本体由 `pip` 从官方 PyPI **原样安装**，不转发、不修改；本仓库只是 Hermes `MemoryProvider` 适配器。详见 [CREDITS.md](CREDITS.md)。

---

## English

Cross-session long-term memory for **Hermes Agent** — a thin bridge that connects
Hermes to the official **[`hy-memory`](https://pypi.org/project/hy-memory/)**
cognitive memory SDK. Remember once, recall everywhere.

> ⚠️ **UNOFFICIAL community bridge.** This project is an independent adapter. It is
> **not** affiliated with, endorsed by, or maintained by Tencent or *alvinfei*. It
> connects Hermes Agent to the official **`hy-memory`** SDK (PyPI · MIT · author
> *alvinfei* · latest `1.2.16`), which it installs **unmodified** via `pip`. All
> memory storage and recall logic lives in that SDK; this repo is only the Hermes
> `MemoryProvider` adapter + setup. See [`CREDITS.md`](CREDITS.md).

---

## 01 · Overview

`hy-memory` is a dual-system ("System 1 + System 2") memory engine: it embeds and
stores every turn (fast path), then uses an LLM in the background to extract facts,
summaries, an identity profile, and an entity graph (slow path). This bridge runs
that engine as a local HTTP server and wires it into Hermes:

- **Auto-recall** — relevant memories are injected before each turn (background
  prefetch, so it stays off the latency path).
- **Auto-capture** — each completed turn is written and distilled in the background.
- **Tools** — `hy_memory_search`, `hy_memory_store`, `hy_memory_status` for explicit use.
- **Modes** — `lite` (vectors only), `pro` (+ LLM extraction), `ultra` (+ System 2 +
  graph). `ultra` is the full experience.

```
Hermes gateway → this adapter → <plugin>/.venv → `python -m hy_memory.server`
                                                   (chromadb vectors + kuzu graph)
                                                          |
                                                 embedder API  +  LLM API
```

## 02 · Prerequisites

- **Hermes Agent** installed and working.
- **Python ≥ 3.8** with `venv` (3.11 / 3.12 recommended — see Troubleshooting for 3.13/3.14).
- An **embedding API key** (OpenAI-compatible; default config uses SiliconFlow
  `BAAI/bge-m3`, 1024-dim).
- *(Optional, for `pro`/`ultra`)* an **LLM API key** (e.g. DeepSeek, OpenRouter).

## 03 · Install

```sh
hermes plugins install lijie2333/hy-memory-hermes-plugin
```

This clones the bridge into `~/.hermes/plugins/hy_memory/`. Then build the SDK
environment (the installer can't create venvs for you):

```sh
sh ~/.hermes/plugins/hy_memory/setup.sh
```

`setup.sh` creates `<plugin>/.venv` and `pip install`s `hy-memory==1.2.16` (plus its
deps) into it. **Why a separate step?** `hermes memory setup` installs deps into the
gateway's Python, but the bridge runs the SDK server from the plugin's own venv — so
the SDK has to live there.

## 04 · Configure (recommended)

```sh
hermes memory setup
```

Pick `hy_memory`, paste your embedder (and optional LLM) API keys. This writes
non-secret config to `~/.hermes/hy_memory.json`, secrets to `~/.hermes/.env`, and
sets `memory.provider: hy_memory` in `config.yaml`.

## 05 · Configure manually (alternative)

Copy the templates into your Hermes home and edit:

```sh
cp ~/.hermes/plugins/hy_memory/hy_memory.json.example ~/.hermes/hy_memory.json
cp ~/.hermes/plugins/hy_memory/.env.example           ~/.hermes/.env   # then fill the keys
```

> Secrets (`MEMORY_EMBEDDER_API_KEY`, `MEMORY_LLM_API_KEY`) go **only** in `~/.hermes/.env`,
> never in `hy_memory.json`. The real config lives in `~/.hermes/`, not the plugin dir.

## 06 · Configuration reference

| Field | Where | Default | Notes |
|---|---|---|---|
| `server_url` | json | `http://127.0.0.1:19527` | local bridge HTTP server |
| `mode` | json | `lite` | `lite` / `pro` / `ultra`; `pro`/`ultra` need `MEMORY_LLM_API_KEY` |
| `user_id` / `agent_id` | json | `hermes-user` / `hermes` | recall namespacing |
| `top_k` | json | `10` | memories injected per turn |
| `embedder_base_url` / `embedder_model` / `embedder_dims` | json | SiliconFlow / `BAAI/bge-m3` / `1024` | OpenAI-compatible; `dims` must match the model |
| `llm_base_url` / `llm_model` | json | — | for `pro` / `ultra` |
| `python` | json | *(blank)* | leave empty — the adapter auto-uses `<plugin>/.venv/bin/python` |
| `MEMORY_EMBEDDER_API_KEY` | `.env` | — | **required** |
| `MEMORY_LLM_API_KEY` | `.env` | — | required for `pro` / `ultra` |

## 07 · Restart

```sh
hermes gateway restart
```

The bridge lazily starts the SDK server on first recall — no need to start it yourself.

## 08 · Verify

```sh
hermes memory status
```

Healthy output looks like:

```
  Provider:  hy_memory
  Status:    available ✓
  Mode:      ultra   (top_k 10)
  Server:    http://127.0.0.1:19527
  VDB:       ok [chroma] (agent_memories_1024, 12 pts)
  Embed:     ok (dims 1024)
  LLM:       ok
```

Round-trip test: ask the agent to remember something, start a new session, and ask
it back — or use the `hy_memory_search` / `hy_memory_store` tools directly.

---

## Troubleshooting

- **`Health: ✗ server not running`** → run `setup.sh`; check `~/.hermes/plugins/hy_memory/hy_memory_server.log`.
- **`Missing credentials`** → `MEMORY_EMBEDDER_API_KEY` isn't in `~/.hermes/.env`.
- **Configured `ultra` but `status` shows `lite`** → `pro`/`ultra` need an LLM key; without
  one the SDK falls back. `hermes memory status` shows the *actual* running mode so you can catch this.
- **Recall feels keyword-blind** → the SDK's default read pipeline is `legacy` (semantic +
  recency/importance weighting; no separate BM25 keyword channel). This is the SDK's own
  default, not a bridge limitation. Keyword/BM25 readers need a non-Chroma vector backend.
- **Python 3.13 / 3.14 wheel build errors** (chromadb/kuzu) → use 3.11 or 3.12:
  `PYTHON=python3.12 sh ~/.hermes/plugins/hy_memory/setup.sh`.

## How it works (for the curious)

- The adapter implements Hermes' `MemoryProvider` interface (`prefetch` / `queue_prefetch`
  for recall, `sync_turn` / `on_session_end` for capture, plus three explicit tools).
- It coexists with Hermes' built-in memory by design (the framework keeps the built-in
  provider always-on and allows one external provider): built-in = compact always-in-prompt
  profile; this bridge = deep semantic vector recall. They are complementary, not conflicting.
- The SDK server is spawned on demand as `python -m hy_memory.server`; API keys are injected
  into its environment from `~/.hermes/.env`.

## License

MIT (the bridge code) — see [`LICENSE`](LICENSE). The `hy-memory` SDK is MIT by
*alvinfei*; see [`CREDITS.md`](CREDITS.md).
