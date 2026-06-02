## HY Memory bridge installed (UNOFFICIAL community bridge)

This bridge connects Hermes Agent to the official **hy-memory** SDK
(PyPI · MIT · by *alvinfei*). It is **not** affiliated with Tencent or the SDK author.

### One required manual step

The installer can't build the SDK's Python environment for you, so run:

```sh
sh ~/.hermes/plugins/hy_memory/setup.sh
```

(On Python 3.13/3.14, prefer `PYTHON=python3.12 sh ~/.hermes/plugins/hy_memory/setup.sh`.)

### Then configure and verify

```sh
hermes memory setup        # choose 'hy_memory', paste your embedder / LLM API keys
hermes gateway restart
hermes memory status       # expect Health OK + VDB / Embed / LLM lines
```

See the README for the config-field table and troubleshooting.
