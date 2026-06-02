from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from agent.memory_provider import MemoryProvider
from tools.registry import tool_error

QUERY_SCHEMA = {
    "name": "hy_memory_search",
    "description": "Search HY Memory for relevant past facts and conversation fragments.",
    "parameters": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "What to search for."},
            "limit": {"type": "integer", "description": "Max results.", "default": 10},
        },
        "required": ["query"],
    },
}

STORE_SCHEMA = {
    "name": "hy_memory_store",
    "description": "Explicitly store an important fact in HY Memory.",
    "parameters": {
        "type": "object",
        "properties": {
            "content": {"type": "string", "description": "Fact or memory to store."},
        },
        "required": ["content"],
    },
}

STATUS_SCHEMA = {
    "name": "hy_memory_status",
    "description": "Check HY Memory bridge status and local server health.",
    "parameters": {"type": "object", "properties": {}, "required": []},
}


class HyMemoryProvider(MemoryProvider):
    def __init__(self):
        self._session_id = ""
        self._hermes_home = ""
        self._saved_config: Dict[str, Any] = {}
        self._server_url = os.environ.get("HY_MEMORY_SERVER_URL", "http://127.0.0.1:19527").rstrip("/")
        self._python = os.environ.get("HY_MEMORY_PYTHON", "")
        self._proc: Optional[subprocess.Popen] = None
        self._sync_thread: Optional[threading.Thread] = None
        self._prefetch_thread: Optional[threading.Thread] = None
        self._prefetch_result = ""
        self._prefetch_lock = threading.Lock()
        self._provider_dir = Path(__file__).resolve().parent
        self._vendor_dir = self._provider_dir / "vendor"
        self._data_dir = Path(os.environ.get("HY_MEMORY_DATA_DIR", str(Path.home() / ".hy_memory")))
        self._write_enabled = True
        self._mode = os.environ.get("HY_MEMORY_MODE", "lite")
        self._user_id_value = os.environ.get("HY_MEMORY_USER_ID", "hermes-user")
        self._agent_id_value = os.environ.get("HY_MEMORY_AGENT_ID", "hermes")
        try:
            self._top_k = int(os.environ.get("HY_MEMORY_TOP_K", "10") or 10)
        except Exception:
            self._top_k = 10

    @property
    def name(self) -> str:
        return "hy_memory"

    def is_available(self) -> bool:
        # Vendored layout (backward-compat): a bundled SDK copy under vendor/.
        if self._vendor_dir.joinpath("hy_memory", "server.py").exists():
            return True
        # pip-installed layout: the official hy-memory SDK lives in the plugin venv.
        return self._sdk_installed_in_venv()

    def _sdk_installed_in_venv(self) -> bool:
        """True if hy_memory is importable from the picked python's environment.

        Fast filesystem probe (no subprocess) so discovery stays cheap — this is
        called for every provider during `hermes memory setup`/`status`. Locate the
        venv that owns _pick_python() and look for a hy_memory package/dist-info in
        its site-packages. Falls back to a one-shot `import hy_memory` only when the
        python isn't a recognizable venv layout (e.g. a bare system python3)."""
        py = self._pick_python()
        try:
            py_path = Path(py)
            if py_path.name and py_path.parent.name == "bin":
                venv_root = py_path.parent.parent
                for sp in venv_root.glob("lib/python*/site-packages"):
                    if (sp / "hy_memory").is_dir() or any(sp.glob("hy_memory-*.dist-info")):
                        return True
                    if any(sp.glob("hy_memory*.egg-link")):
                        return True
                return False
        except Exception:
            pass
        try:
            r = subprocess.run([py, "-c", "import hy_memory"], capture_output=True, timeout=8)
            return r.returncode == 0
        except Exception:
            return False

    def get_config_schema(self):
        return [
            {"key": "server_url", "description": "HY Memory server URL", "default": "http://127.0.0.1:19527"},
            {"key": "python", "description": "Python executable for the HY Memory server (optional)"},
            {"key": "mode", "description": "HY Memory mode", "default": "lite", "choices": ["lite", "pro", "ultra"]},
            {"key": "user_id", "description": "User identifier", "default": "hermes-user"},
            {"key": "agent_id", "description": "Agent identifier", "default": "hermes"},
            {"key": "top_k", "description": "Max recalled memories injected per turn (official default 10)", "default": "10"},
            {"key": "embedder_api_key", "description": "Embedding API key for HY Memory recall", "secret": True, "required": True, "env_var": "MEMORY_EMBEDDER_API_KEY"},
            {"key": "embedder_base_url", "description": "Embedding API base URL (OpenAI-compatible)", "default": "https://api.siliconflow.cn/v1"},
            {"key": "embedder_model", "description": "Embedding model name", "default": "BAAI/bge-m3"},
            {"key": "embedder_dims", "description": "Embedding vector dimensions", "default": "1024"},
            {"key": "llm_api_key", "description": "Optional LLM API key for HY Memory extraction (needed for pro/ultra)", "secret": True, "env_var": "MEMORY_LLM_API_KEY"},
            {"key": "llm_base_url", "description": "Optional LLM API base URL", "default": ""},
            {"key": "llm_model", "description": "Optional LLM model name", "default": ""},
        ]

    def save_config(self, values: Dict[str, Any], hermes_home: str) -> None:
        config_path = Path(hermes_home) / "hy_memory.json"
        existing: Dict[str, Any] = {}
        if config_path.exists():
            try:
                existing = json.loads(config_path.read_text(encoding="utf-8"))
            except Exception:
                existing = {}
        existing.update({k: v for k, v in values.items() if v is not None and v != ""})
        config_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def initialize(self, session_id: str, **kwargs) -> None:
        self._session_id = session_id
        self._hermes_home = str(kwargs.get("hermes_home") or "")
        self._write_enabled = kwargs.get("agent_context", "primary") not in {"cron", "flush", "subagent"}
        self._saved_config = self._load_saved_config(self._hermes_home)
        self._server_url = str(os.environ.get("HY_MEMORY_SERVER_URL") or self._saved_config.get("server_url") or self._server_url).rstrip("/")
        self._python = str(os.environ.get("HY_MEMORY_PYTHON") or self._saved_config.get("python") or self._python).strip()
        self._data_dir = Path(os.environ.get("HY_MEMORY_DATA_DIR") or self._saved_config.get("data_dir") or str(self._data_dir))
        self._mode = str(os.environ.get("HY_MEMORY_MODE") or self._saved_config.get("mode") or self._mode).strip() or "lite"
        self._user_id_value = str(os.environ.get("HY_MEMORY_USER_ID") or self._saved_config.get("user_id") or self._user_id_value).strip() or "hermes-user"
        self._agent_id_value = str(os.environ.get("HY_MEMORY_AGENT_ID") or self._saved_config.get("agent_id") or self._agent_id_value).strip() or "hermes"
        try:
            self._top_k = int(str(os.environ.get("HY_MEMORY_TOP_K") or self._saved_config.get("top_k") or self._top_k))
        except Exception:
            self._top_k = 10
        if self._top_k <= 0:
            self._top_k = 10

    def system_prompt_block(self) -> str:
        return (
            "# HY Memory\n"
            "Bridge provider installed. Use hy_memory_search for explicit recall, "
            "hy_memory_store for explicit writes, hy_memory_status for diagnostics."
        )

    def prefetch(self, query: str, *, session_id: str = "") -> str:
        # Prefer the result a prior queue_prefetch() warmed in the background, so
        # recall stays off the per-turn critical path (the ~0.5-1s search ran
        # during the inter-turn gap). Fall back to a synchronous search only on a
        # cold cache (e.g. the very first turn, before any queue_prefetch).
        if self._prefetch_thread and self._prefetch_thread.is_alive():
            self._prefetch_thread.join(timeout=3.0)
        with self._prefetch_lock:
            cached = self._prefetch_result
            self._prefetch_result = ""
        if cached:
            return cached
        if not query.strip():
            return ""
        return self._search_format(query)

    def queue_prefetch(self, query: str, *, session_id: str = "") -> None:
        # Warm the next turn's recall in the background (mem0-style) so the next
        # prefetch() returns instantly from cache instead of blocking on a search.
        if not query.strip():
            return
        if self._prefetch_thread and self._prefetch_thread.is_alive():
            return

        def _run():
            text = self._search_format(query)
            with self._prefetch_lock:
                self._prefetch_result = text

        self._prefetch_thread = threading.Thread(target=_run, daemon=True, name="hy-memory-prefetch")
        self._prefetch_thread.start()

    def _search_format(self, query: str) -> str:
        try:
            self._ensure_server()
            result = self._request("POST", "/api/v1/search", {
                "query": query[:1000],
                "limit": self._top_k,
                "user_ids": [self._user_id()],
                "agent_ids": [self._agent_id()],
            })
            return self._format_prefetch(result)
        except Exception:
            return ""

    def sync_turn(self, user_content: str, assistant_content: str, *, session_id: str = "", messages: Optional[List[Dict[str, Any]]] = None) -> None:
        if not self._write_enabled:
            return
        if not (user_content or "").strip() or not (assistant_content or "").strip():
            return

        content = [
            {"role": "user", "content": user_content[:4000]},
            {"role": "assistant", "content": assistant_content[:4000]},
        ]

        def _run():
            try:
                self._ensure_server()
                self._request("POST", "/api/v1/add", {
                    "data": content,
                    "user_id": self._user_id(),
                    "agent_id": self._agent_id(),
                    "session_id": self._session_id,
                    "metadata": {"source": "hermes", "type": "conversation_turn"},
                })
            except Exception:
                pass

        if self._sync_thread and self._sync_thread.is_alive():
            self._sync_thread.join(timeout=1.0)
        self._sync_thread = threading.Thread(target=_run, daemon=True, name="hy-memory-sync")
        self._sync_thread.start()

    def on_memory_write(self, action: str, target: str, content: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        if action not in {"add", "replace"} or not content.strip() or not self._write_enabled:
            return
        try:
            self._ensure_server()
            self._request("POST", "/api/v1/add", {
                "data": f"[{target}] {content.strip()}",
                "user_id": self._user_id(),
                "agent_id": self._agent_id(),
                "session_id": self._session_id,
                "metadata": {"source": "hermes_memory", "target": target, "type": "explicit_memory"},
            })
        except Exception:
            pass

    def get_tool_schemas(self) -> List[Dict[str, Any]]:
        return [QUERY_SCHEMA, STORE_SCHEMA, STATUS_SCHEMA]

    def handle_tool_call(self, tool_name: str, args: Dict[str, Any], **kwargs) -> str:
        try:
            if tool_name == "hy_memory_search":
                query = str(args.get("query") or "").strip()
                if not query:
                    return tool_error("query is required")
                self._ensure_server()
                result = self._request("POST", "/api/v1/search", {
                    "query": query,
                    "limit": int(args.get("limit") or self._top_k),
                    "user_ids": [self._user_id()],
                    "agent_ids": [self._agent_id()],
                })
                return json.dumps({"result": self._format_prefetch(result) or result}, ensure_ascii=False)
            if tool_name == "hy_memory_store":
                content = str(args.get("content") or "").strip()
                if not content:
                    return tool_error("content is required")
                self._ensure_server()
                result = self._request("POST", "/api/v1/add", {
                    "data": content,
                    "user_id": self._user_id(),
                    "agent_id": self._agent_id(),
                    "session_id": self._session_id,
                    "metadata": {"source": "hermes_tool", "type": "explicit_store"},
                })
                return json.dumps(result, ensure_ascii=False)
            if tool_name == "hy_memory_status":
                status = self._status()
                return json.dumps(status, ensure_ascii=False)
            return tool_error(f"Unknown tool: {tool_name}")
        except Exception as e:
            return tool_error(str(e))

    def on_session_end(self, messages: Optional[List[Dict[str, Any]]] = None) -> None:
        # Graceful session end: block until the last turn's async write actually
        # lands, so short / single-turn sessions don't lose their final exchange
        # (sync_turn writes in a daemon thread that otherwise only joins on the
        # NEXT turn). A hard SIGKILL can still cut this; it covers normal exit.
        self._flush(timeout=10.0)

    def shutdown(self) -> None:
        self._flush(timeout=10.0)
        if self._prefetch_thread and self._prefetch_thread.is_alive():
            self._prefetch_thread.join(timeout=2.0)
        self._prefetch_thread = None

    def _flush(self, timeout: float = 10.0) -> None:
        if self._sync_thread and self._sync_thread.is_alive():
            self._sync_thread.join(timeout=timeout)
        self._sync_thread = None

    def _user_id(self) -> str:
        return self._user_id_value

    def _agent_id(self) -> str:
        return self._agent_id_value

    def _load_saved_config(self, hermes_home: str) -> Dict[str, Any]:
        if not hermes_home:
            return {}
        config_path = Path(hermes_home) / "hy_memory.json"
        if not config_path.exists():
            return {}
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _pick_python(self) -> str:
        candidates = [
            self._python,
            str(self._provider_dir / ".venv" / "bin" / "python"),
            os.environ.get("PYTHON", ""),
            "python3",
        ]
        for c in candidates:
            if c and (c == "python3" or Path(c).exists()):
                return c
        return "python3"

    def _ensure_server(self) -> None:
        if self._health_ok():
            return
        self._start_server()
        deadline = time.time() + 8.0
        last_error = "server did not become healthy"
        while time.time() < deadline:
            if self._health_ok():
                return
            time.sleep(0.25)
        raise RuntimeError(last_error)

    def _health_ok(self) -> bool:
        try:
            self._request("GET", "/healthz", None, timeout=2.0)
            return True
        except Exception:
            return False

    def _start_server(self) -> None:
        if self._proc and self._proc.poll() is None:
            return
        python = self._pick_python()
        parsed = urllib.parse.urlparse(self._server_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 19527
        if not self._port_is_free(host, port) and not self._health_ok():
            raise RuntimeError(f"Port {port} is occupied and HY Memory healthcheck failed")

        env = os.environ.copy()
        # Only put the vendored SDK on PYTHONPATH when a vendored copy actually
        # exists. In pip-install mode the venv's python imports hy_memory directly
        # from site-packages, so a vendor PYTHONPATH would be pointless (or inject a
        # non-existent path).
        if self._vendor_dir.joinpath("hy_memory", "server.py").exists():
            vendor_parent = str(self._vendor_dir)
            env["PYTHONPATH"] = vendor_parent + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        self._inject_credentials(env)
        env.setdefault("HY_MEMORY_SERVER_PORT", str(port))
        env.setdefault("MEMORY_DATA_DIR", str(self._data_dir))
        env.setdefault("MEMORY_MODE", self._mode or "lite")
        if self._saved_config.get("embedder_base_url"):
            env.setdefault("MEMORY_EMBEDDER_BASE_URL", str(self._saved_config["embedder_base_url"]))
        if self._saved_config.get("embedder_model"):
            env.setdefault("MEMORY_EMBEDDER_MODEL", str(self._saved_config["embedder_model"]))
        if self._saved_config.get("embedder_dims"):
            env.setdefault("MEMORY_EMBEDDING_DIMS", str(self._saved_config["embedder_dims"]))
        if self._saved_config.get("llm_base_url"):
            env.setdefault("MEMORY_LLM_BASE_URL", str(self._saved_config["llm_base_url"]))
        if self._saved_config.get("llm_model"):
            env.setdefault("MEMORY_LLM_MODEL", str(self._saved_config["llm_model"]))
        log_path = self._provider_dir / "hy_memory_server.log"
        log_fp = open(log_path, "ab")
        self._proc = subprocess.Popen(
            [python, "-m", "hy_memory.server", "--port", str(port)],
            cwd=str(self._provider_dir),
            env=env,
            stdout=log_fp,
            stderr=subprocess.STDOUT,
        )

    def _port_is_free(self, host: str, port: int) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.5)
            return sock.connect_ex((host, port)) != 0

    def _inject_credentials(self, env: Dict[str, str]) -> None:
        """Make the spawned server self-sufficient for credentials.

        The vendored hy_memory SDK reads MEMORY_EMBEDDER_API_KEY / MEMORY_LLM_API_KEY
        from the process environment. Previously this adapter relied on the parent
        process (the gateway) having already sourced ~/.hermes/.env, plus a fragile
        dotenv-walk side-effect inside the vendored code. If neither happened, the
        embedder got no api_key and recall crashed with "Missing credentials".

        Here we explicitly guarantee the keys are present: keep whatever the parent
        env already provides, and fill any missing key from <hermes_home>/.env.
        Secrets live ONLY in .env by design — we never read them from hy_memory.json.
        """
        needed = ["MEMORY_EMBEDDER_API_KEY", "MEMORY_LLM_API_KEY"]
        if all(env.get(k) for k in needed):
            return
        dotenv_path = Path(self._hermes_home) / ".env" if self._hermes_home else (Path.home() / ".hermes" / ".env")
        if not dotenv_path.exists():
            return
        file_vals = self._parse_dotenv(dotenv_path)
        for key in needed:
            if not env.get(key) and file_vals.get(key):
                env[key] = file_vals[key]
        # OpenAI-compatible fallbacks the SDK also honours, only if still unset.
        if not env.get("EMBEDDING_API_KEY") and env.get("MEMORY_EMBEDDER_API_KEY"):
            env["EMBEDDING_API_KEY"] = env["MEMORY_EMBEDDER_API_KEY"]
        if not env.get("LLM_API_KEY") and env.get("MEMORY_LLM_API_KEY"):
            env["LLM_API_KEY"] = env["MEMORY_LLM_API_KEY"]

    @staticmethod
    def _parse_dotenv(path: Path) -> Dict[str, str]:
        vals: Dict[str, str] = {}
        try:
            for raw in path.read_text(encoding="utf-8").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                key = key.strip()
                if key.startswith("export "):
                    key = key[len("export "):].strip()
                val = val.strip().strip('"').strip("'")
                if key:
                    vals[key] = val
        except Exception:
            return vals
        return vals

    def _status(self) -> Dict[str, Any]:
        # Surface the *running* config (mode, top_k, identity) alongside live
        # health so the actual mode can be self-checked — otherwise a silent
        # fallback to lite (no LLM extraction) is invisible.
        data: Dict[str, Any] = {
            "provider": self.name,
            "server_url": self._server_url,
            "sdk_source": (
                str(self._vendor_dir / "hy_memory")
                if self._vendor_dir.joinpath("hy_memory", "server.py").exists()
                else f"pip:{self._pick_python()}"
            ),
            "python": self._pick_python(),
            "mode": self._mode,
            "top_k": self._top_k,
            "user_id": self._user_id(),
            "agent_id": self._agent_id(),
            "health": False,
        }
        try:
            self._ensure_server()
            self._request("GET", "/healthz", None, timeout=2.0)
            data["health"] = True
            for path, key in (("/info", "info"), ("/api/v1/status", "deep_status")):
                try:
                    data[key] = self._request("GET", path, None, timeout=3.0)
                except Exception as e:
                    data[key + "_error"] = str(e)
        except Exception as e:
            data["error"] = str(e)
        return data

    def cli_status(self) -> List[str]:
        """Concise live-health lines for `hermes memory status`. Read-only and
        NEVER spawns the server (a status check shouldn't have side effects).
        Reads the running config from hy_memory.json so the real mode/top_k show
        even on a fresh, un-initialized provider instance."""
        home = self._hermes_home or str(Path.home() / ".hermes")
        cfg = self._load_saved_config(home)
        server_url = str(os.environ.get("HY_MEMORY_SERVER_URL") or cfg.get("server_url") or self._server_url).rstrip("/")
        mode = str(os.environ.get("HY_MEMORY_MODE") or cfg.get("mode") or self._mode)
        top_k = cfg.get("top_k") or self._top_k
        lines = [f"Mode:      {mode}   (top_k {top_k})", f"Server:    {server_url}"]

        def _get(path: str) -> Any:
            req = urllib.request.Request(server_url + path, method="GET")
            with urllib.request.urlopen(req, timeout=2.5) as resp:
                body = resp.read().decode("utf-8")
                return json.loads(body) if body else {}

        try:
            _get("/healthz")
        except Exception:
            lines.append("Health:    ✗ server not running (auto-starts on next recall)")
            return lines
        try:
            ds = _get("/api/v1/status")
            lines.append(f"VDB:       {ds.get('vdb','?')} [{ds.get('vdb_provider','?')}] ({ds.get('vdb_collection','?')}, {ds.get('vdb_points','?')} pts)")
            lines.append(f"Embed:     {ds.get('embed','?')} (dims {ds.get('embed_dims','?')})")
            lines.append(f"LLM:       {ds.get('llm','?')}")
        except Exception as e:
            lines.append(f"Health:    healthz ok; deep status unavailable ({e})")
        return lines

    def _request(self, method: str, path: str, payload: Optional[Dict[str, Any]], timeout: float = 20.0) -> Any:
        url = self._server_url + path
        data = None
        headers = {"Content-Type": "application/json"}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8")
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HY Memory HTTP {e.code}: {body}")

    def _format_prefetch(self, result: Any) -> str:
        if not isinstance(result, dict):
            return ""
        memories = (((result.get("memories") or {}).get("normal") or []) +
                    ((result.get("memories") or {}).get("profile") or []) +
                    ((result.get("memories") or {}).get("proactive") or []))
        if not memories:
            return ""
        lines = ["## HY Memory Context"]
        for item in memories[: self._top_k]:
            content = str(item.get("content") or "").strip()
            if not content:
                continue
            score = item.get("score")
            prefix = f"[{score:.2f}] " if isinstance(score, (int, float)) else "- "
            lines.append(prefix + content[:500])
        return "\n".join(lines)


def register(ctx) -> None:
    ctx.register_memory_provider(HyMemoryProvider())
