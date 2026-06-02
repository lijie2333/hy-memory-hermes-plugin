# Credits & Attribution

This project is an **unofficial community bridge**. It is not affiliated with,
endorsed by, or maintained by any of the parties below.

## HY Memory SDK — the engine

All memory storage, extraction, and recall logic lives in the **`hy-memory`**
Python SDK, which this bridge installs unmodified from PyPI at setup time.

- Package: [`hy-memory`](https://pypi.org/project/hy-memory/) on PyPI
- License: **MIT**
- Author: **alvinfei**
- Summary: "HY Memory — Industrial-grade dual-system cognitive memory framework"

This bridge does **not** vendor, redistribute, or modify the SDK — it pins a
version and `pip install`s it into a local venv, exactly as the official
OpenClaw plugin does.

## Prior art

- The official **OpenClaw × Hy-Memory** plugin (`openclaw-hy-memory`, MIT)
  established the pattern of running the SDK as a local Python HTTP subprocess
  and the 8-step onboarding flow this README mirrors.
- Official docs: https://memory.hunyuan.tencent.com/

## This repository

The bridge/adapter code (`__init__.py`, `plugin.yaml`, `setup.sh`, docs) is the
original work in this repo, MIT-licensed — see `LICENSE`. It implements the
Hermes Agent `MemoryProvider` interface so the SDK above can be used from
Hermes the same way it is used from OpenClaw.
