"""Launcher desktop leve para FIFA 14 Studio (Windows).

Usa Microsoft Edge WebView2 (via pywebview) no mesmo processo do FastAPI,
eliminando o Electron/Chromium embutido e reduzindo o .exe para ~18-25 MB.
"""

from __future__ import annotations

import multiprocessing
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path


def _base_resource_dir() -> Path:
    """Retorna a pasta de recursos (sys._MEIPASS no .exe ou raiz do repo em dev)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parents[1]


def _pick_free_port(preferred: int = 8000) -> int:
    """Usa a porta 8000 se livre; caso contrário escolhe uma porta local disponível."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            s.bind(("127.0.0.1", 0))
            return int(s.getsockname()[1])


def _wait_for_health(url: str, timeout_s: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/api/health", timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            time.sleep(0.2)
    return False


def main() -> None:
    multiprocessing.freeze_support()

    base_dir = _base_resource_dir()
    data_dir = Path.home() / "Documents" / "FIFA 14 Studio"
    data_dir.mkdir(parents=True, exist_ok=True)

    # Define variáveis ANTES de importar backend.app.main (pois players.py e t3db_bridge.py leem no import)
    os.environ.setdefault("FIFA14_STUDIO_DATA_DIR", str(data_dir))
    os.environ.setdefault("FIFA14_DIST_DIR", str(base_dir / "dist"))
    os.environ.setdefault("FIFA14_WORKER_DIR", str(base_dir / "scripts" / "t3db_worker"))

    # Imports após configurar o ambiente
    import uvicorn
    import webview
    from backend.app.main import app

    port = _pick_free_port(8000)
    url = f"http://127.0.0.1:{port}"

    # log_config=None evita erro de isatty() quando compilado com --noconsole no Windows
    server = uvicorn.Server(
        uvicorn.Config(
            app=app,
            host="127.0.0.1",
            port=port,
            log_config=None,
            access_log=False,
        )
    )
    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()

    _wait_for_health(url)

    webview.create_window(
        title="FIFA 14 Studio",
        url=url,
        width=1360,
        height=860,
        min_size=(960, 620),
        background_color="#0f1115",
    )
    webview.start()

    server.should_exit = True
    server_thread.join(timeout=2.0)


if __name__ == "__main__":
    main()
