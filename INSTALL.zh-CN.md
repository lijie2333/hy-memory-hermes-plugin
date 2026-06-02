# Hermes Agent × Hy-Memory · 安装指南

通过一行命令把官方 **Hy-Memory** 记忆框架接入 **Hermes Agent**，完成 LLM 与 Embedding 服务配置后，即可让你的 Agent 拥有跨会话的长期记忆能力。

> ⚠️ **本项目是非官方社区桥接。** 与腾讯、Hy-Memory 作者（*alvinfei*）均无隶属关系。它把官方 [`hy-memory`](https://pypi.org/project/hy-memory/)（PyPI · MIT）SDK 接进 Hermes，SDK 本体由 `pip` 原样安装、不做任何转发或修改。本指南的结构参考官方 [OpenClaw × Hy-Memory Quick Start](https://memory.hunyuan.tencent.com/openclaw/) 改写。

---

## Step 01 · 概览

Hy-Memory 以 Hermes 插件形式分发。插件按需拉起一个随插件运行的本地 Python 进程，对外提供记忆读写服务，Hermes 通过该进程完成**自动召回**与**自动写入**。

与官方 OpenClaw 版的唯一区别：本桥接**不打包 SDK**，而是用一个 `setup.sh` 脚本从官方 PyPI 安装 `hy-memory`（和官方插件内部做法一致）。

## Step 02 · 前置条件

- **Hermes Agent**
  已在本机安装并可执行 `hermes` 命令，建议更新到最新版本。
- **Python 运行环境**
  Python ≥ 3.8（推荐 3.11 / 3.12）。插件将以子进程形式拉起 hy_memory 服务。
- **LLM 服务**
  已申请可用的 LLM API Key（示例用 DeepSeek，亦可用 OpenRouter / 腾讯混元 / 本地部署）。
- **Embedding 服务**
  已申请可用的 Embedding API Key（示例用 SiliconFlow 的 `BAAI/bge-m3`，1024 维）。

## Step 03 · 安装插件

使用 Hermes 插件管理命令从 GitHub 一键安装：

```bash
hermes plugins install lijie2333/hy-memory-hermes-plugin
```

这会把桥接克隆到 `~/.hermes/plugins/hy_memory/`。

> **为什么安装后还要再跑一步 `setup.sh`？**
> `hermes plugins install` 只负责克隆代码，不会创建 Python 虚拟环境、也不会装依赖。而记忆 SDK（`hy-memory`）需要装进插件**自己的** venv 里（适配器是从该 venv 启动服务的）。所以安装后需手动跑一次 `setup.sh` 建环境。

## Step 04 · 建立 SDK 环境 + 初始化配置（推荐）

先建 SDK 环境：

```bash
sh ~/.hermes/plugins/hy_memory/setup.sh
```

脚本会在插件目录下建 `.venv` 并 `pip install hy-memory==1.2.16`（自动拉取 chromadb、kuzu、openai 等依赖，约几分钟）。

> Python 3.13 / 3.14 若遇到 chromadb/kuzu 轮子编译问题，改用：
> `PYTHON=python3.12 sh ~/.hermes/plugins/hy_memory/setup.sh`

再用交互式向导填配置：

```bash
hermes memory setup
```

按提示选择 `hy_memory`，依次输入 LLM 与 Embedding 服务的 model、apiKey、endpoint，插件会自动写入配置文件 `~/.hermes/hy_memory.json`，密钥写入 `~/.hermes/.env`。

> 首次接入推荐走 `hermes memory setup`，能避免手写 JSON 时的格式错误。如需调整参数（如 topK、mode 等），可后续直接编辑配置文件。

## Step 05 · 手动配置（可选）

如已熟悉配置结构，也可直接复制模板手改：

```bash
cp ~/.hermes/plugins/hy_memory/hy_memory.json.example ~/.hermes/hy_memory.json
cp ~/.hermes/plugins/hy_memory/.env.example           ~/.hermes/.env   # 然后填入密钥
```

`~/.hermes/hy_memory.json` 示例（下方用 DeepSeek 作 LLM、SiliconFlow 的 `BAAI/bge-m3` 作 Embedding）：

```json
{
  "server_url": "http://127.0.0.1:19527",
  "mode": "ultra",
  "user_id": "hermes-user",
  "agent_id": "hermes",
  "embedder_base_url": "https://api.siliconflow.cn/v1",
  "embedder_model": "BAAI/bge-m3",
  "embedder_dims": 1024,
  "llm_base_url": "https://api.deepseek.com",
  "llm_model": "deepseek-chat",
  "top_k": 10
}
```

`~/.hermes/.env` 只放密钥（**绝不要写进 json**）：

```bash
MEMORY_EMBEDDER_API_KEY=你的_SiliconFlow_key
MEMORY_LLM_API_KEY=你的_DeepSeek_key
```

> **关于 LLM 选型**
> 示例用 DeepSeek（OpenAI 兼容协议），开箱即用。也可替换为 OpenRouter 上的 `tencent/hy3-preview`、腾讯云托管 API，或本地 vLLM/SGLang 部署的 endpoint —— 保持 OpenAI 兼容协议、替换 `llm_base_url` / `llm_model` 即可。`lite` 模式不需要 LLM；`pro` / `ultra` 需要。

> **关于 Embedding 选型**
> 示例用 SiliconFlow 的 `BAAI/bge-m3`（OpenAI 兼容、输出 1024 维）。如需改用其他服务（OpenAI、阿里 DashScope、本地模型），替换 `embedder_model` / `embedder_base_url` / `embedder_dims` 即可，**`dims` 必须与所选模型一致**。

## Step 06 · 配置字段说明

| 字段 | 位置 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `server_url` | json | `http://127.0.0.1:19527` | 本地记忆服务地址 |
| `mode` | json | `lite` | 处理档位：`lite`（纯向量）/ `pro`（+LLM 提取）/ `ultra`（+System2+图谱）。pro/ultra 需 LLM key |
| `user_id` / `agent_id` | json | `hermes-user` / `hermes` | 记忆按此区分用户/Agent |
| `top_k` | json | `10` | 每轮自动召回的最大记忆条数 |
| `embedder_base_url` / `embedder_model` / `embedder_dims` | json | SiliconFlow / `BAAI/bge-m3` / `1024` | Embedding 服务（OpenAI 兼容）；dims 需与模型一致 |
| `llm_base_url` / `llm_model` | json | — | LLM 服务（pro/ultra 用） |
| `python` | json | *(留空)* | 留空即可，适配器自动用 `<插件>/.venv/bin/python` |
| `MEMORY_EMBEDDER_API_KEY` | `.env` | — | **必填**，Embedding 密钥 |
| `MEMORY_LLM_API_KEY` | `.env` | — | pro/ultra 必填，LLM 密钥 |

## Step 07 · 重启网关

配置完成后，重启 Hermes 网关，让它加载记忆 provider：

```bash
hermes gateway restart
```

> 服务本身无需手动启动——首次召回时桥接会自动拉起 `python -m hy_memory.server`。

## Step 08 · 验证安装

执行 status 命令检查 Hy-Memory 是否就绪。看到类似下方输出即表示成功：

```bash
hermes memory status
```

```
  Provider:  hy_memory
  Status:    available ✓
  Mode:      ultra   (top_k 10)
  Server:    http://127.0.0.1:19527
  VDB:       ok [chroma] (agent_memories_1024, 12 pts)
  Embed:     ok (dims 1024)
  LLM:       ok
```

**关键字段含义**

- `Status: available ✓`：插件已被 Hermes 识别并加载。
- `Mode`：当前实际运行的档位（可据此发现是否静默退回了 lite）。
- `VDB`：向量库连接状态。示例用本地 chroma，已建 `agent_memories_1024` 集合。
- `Embed` / `LLM`：Embedding 与 LLM 服务可达性；`dims` 需与配置一致。

> 想看更深的诊断，可在对话中直接让 Agent 调用 `hy_memory_status` 工具。

---

## 故障排查

| 现象 | 处理 |
| --- | --- |
| `Health: ✗ server not running` | 跑 `setup.sh`；看 `~/.hermes/plugins/hy_memory/hy_memory_server.log` |
| `Missing credentials` | `~/.hermes/.env` 里缺 `MEMORY_EMBEDDER_API_KEY` |
| 配了 `ultra` 但 status 显示 `lite` | pro/ultra 需 LLM key，缺了会静默退档；status 的 `Mode` 行可看真实档位 |
| 关键词精确匹配召回偏弱 | SDK 默认读管线是 `legacy`（语义召回，无独立 BM25 关键词通道）——这是 SDK 官方默认，非桥接缩水 |
| Python 3.13/3.14 装依赖报错 | 用 3.11/3.12：`PYTHON=python3.12 sh setup.sh` |

更多说明见 [README](README.md) 与 [CREDITS](CREDITS.md)。
