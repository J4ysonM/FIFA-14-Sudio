"""Launcher desktop leve para FIFA 14 Studio (Windows).

Usa Microsoft Edge WebView2 (via pywebview) no mesmo processo do FastAPI,
eliminando o Electron/Chromium embutido.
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


# Configura caminhos ANTES de importar backend.app.main (lidos no import pelos módulos)
_BASE_DIR = _base_resource_dir()
if str(_BASE_DIR) not in sys.path:
    sys.path.insert(0, str(_BASE_DIR))

_DATA_DIR = Path.home() / "Documents" / "FIFA 14 Studio"
_DATA_DIR.mkdir(parents=True, exist_ok=True)

os.environ.setdefault("FIFA14_STUDIO_DATA_DIR", str(_DATA_DIR))
os.environ.setdefault("FIFA14_DIST_DIR", str(_BASE_DIR / "dist"))
os.environ.setdefault("FIFA14_WORKER_DIR", str(_BASE_DIR / "scripts" / "t3db_worker"))

# Imports no topo para o PyInstaller rastrear automaticamente todo o backend e o webview
import uvicorn  # noqa: E402
import webview  # noqa: E402
from backend.app.api.system import get_close_guard_state, set_force_close  # noqa: E402
from backend.app.main import app  # noqa: E402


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


def _show_error_dialog(message: str) -> None:
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, message, "FIFA 14 Studio", 0x10)
            return
        except Exception:
            pass
    print(f"[FIFA 14 Studio] {message}", file=sys.stderr)


def _confirm_native_close(snap: dict[str, object]) -> bool:
    """Fallback nativo do Windows caso a interface web ainda não responda."""
    loc = str(snap.get("locale") or "pt-BR")
    has_unsaved = bool(snap.get("has_unsaved"))
    project_name = str(snap.get("project_name") or "").strip()

    if loc == "en":
        title = "Confirm exit — FIFA 14 Studio"
        if has_unsaved:
            msg = "You have unsaved changes. Are you sure you want to abandon them and exit?"
        elif project_name:
            msg = f'Project "{project_name}" is currently open for editing. Are you sure you want to close FIFA 14 Studio?'
        else:
            msg = "Are you sure you want to close FIFA 14 Studio?"
    elif loc == "es":
        title = "Confirmar salida — FIFA 14 Studio"
        if has_unsaved:
            msg = "Tienes cambios sin guardar. ¿Seguro que quieres abandonarlos y salir?"
        elif project_name:
            msg = f'El proyecto "{project_name}" está abierto en edición. ¿Seguro que quieres cerrar FIFA 14 Studio?'
        else:
            msg = "¿Seguro que quieres cerrar FIFA 14 Studio?"
    else:
        title = "Confirmar saída — FIFA 14 Studio"
        if has_unsaved:
            msg = "Você tem alterações não salvas. Tem certeza que deseja abandoná-las e sair?"
        elif project_name:
            msg = f'O projeto "{project_name}" está aberto em edição. Tem certeza que deseja fechar o FIFA 14 Studio?'
        else:
            msg = "Tem certeza que deseja fechar o FIFA 14 Studio?"

    if sys.platform == "win32":
        try:
            import ctypes

            # MB_YESNO (0x04) | MB_ICONWARNING (0x30) | MB_DEFBUTTON2 (0x100) -> IDYES == 6
            result = ctypes.windll.user32.MessageBoxW(0, msg, title, 0x04 | 0x30 | 0x100)
            return result == 6
        except Exception:
            pass
    return True


def main() -> None:
    multiprocessing.freeze_support()

    try:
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

        if not _wait_for_health(url):
            _show_error_dialog(
                "Não foi possível iniciar o servidor interno do FIFA 14 Studio.\n"
                "Verifique se o antivírus não bloqueou o executável e tente novamente."
            )
            server.should_exit = True
            return

        win = webview.create_window(
            title="FIFA 14 Studio",
            url=url,
            width=1360,
            height=860,
            min_size=(960, 620),
            background_color="#f0f0f0",
        )

        def _on_closing() -> bool:
            snap = get_close_guard_state()
            if snap.get("force_close") or not snap.get("should_confirm"):
                return True

            def _notify_ui_or_fallback() -> None:
                time.sleep(0.02)
                try:
                    win.evaluate_js("window.dispatchEvent(new CustomEvent('fifa14:close-requested'));")
                    return
                except Exception:
                    pass
                if _confirm_native_close(snap):
                    set_force_close(True)
                    try:
                        win.destroy()
                    except Exception:
                        pass

            threading.Thread(target=_notify_ui_or_fallback, daemon=True).start()
            return False

        win.events.closing += _on_closing

        import inspect

        _icon_path = _BASE_DIR / "assets" / "icon.ico"
        _start_kwargs: dict[str, object] = {}
        if _icon_path.is_file() and "icon" in inspect.signature(webview.start).parameters:
            _start_kwargs["icon"] = str(_icon_path)

        webview.start(**_start_kwargs)

        server.should_exit = True
        server_thread.join(timeout=2.0)
    except Exception as exc:
        _show_error_dialog(
            f"Ocorreu um erro ao abrir o FIFA 14 Studio:\n{exc}\n\n"
            "Certifique-se de ter o Microsoft Edge WebView2 Runtime instalado no Windows."
        )


if __name__ == "__main__":
    main()
