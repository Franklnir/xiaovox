"""Source and PyInstaller launcher; the installed command uses src.cli."""

import os
import sys

# A frozen executable is a bootloader, not a Python interpreter. Dispatch its
# private worker mode before importing CLI/configuration or any GUI runtime.
# The static import also makes PyInstaller collect the bundled worker module.
if __name__ == "__main__" and sys.argv[1:] == ["--mcp-plugin-worker"]:
    from src.mcp.plugins.subprocess_worker import main as worker_main

    raise SystemExit(worker_main())

from src.cli import main

if __name__ == "__main__":
    # Ensure UTF-8 console streams on Windows (prevents cp1252 UnicodeEncodeError in logs).
    os.environ.setdefault("PYTHONUTF8", "1")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    for _stream in (sys.stdout, sys.stderr):
        if _stream is not None and hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    raise SystemExit(main())
