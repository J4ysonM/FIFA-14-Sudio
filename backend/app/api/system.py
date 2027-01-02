"""Rotas locais de facilidade no Windows: detecção do FIFA 14, seletor nativo e abrir pastas."""

from __future__ import annotations

import os
import platform
import string
import sys
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from backend.app.api.patcher import BACKUPS_DIR, EXPORTS_DIR
from backend.app.api.players import PROJECTS_DIR, SAFE_PROJECT_ID
from backend.app.core.safety import detect_documents_fifa_dir

router = APIRouter(prefix="/api/system", tags=["system"])


class BrowseFileRequest(BaseModel):
    kind: str = "db"  # "db" | "xml" | "folder" | "lan"
    initial_dir: str | None = None


class OpenFolderRequest(BaseModel):
    target: str  # "projects" | "backups" | "exports" | "documents_fifa" | "project_assets" | "custom"
    project_id: str | None = None
    path: str | None = None


class CloseGuardRequest(BaseModel):
    should_confirm: bool = False
    has_unsaved: bool = False
    project_name: str = ""
    locale: str = "pt-BR"


_CLOSE_GUARD_LOCK = threading.Lock()
_CLOSE_GUARD_STATE: dict[str, Any] = {
    "should_confirm": False,
    "has_unsaved": False,
    "project_name": "",
    "locale": "pt-BR",
    "force_close": False,
}


def get_close_guard_state() -> dict[str, Any]:
    with _CLOSE_GUARD_LOCK:
        return dict(_CLOSE_GUARD_STATE)


def set_force_close(value: bool) -> None:
    with _CLOSE_GUARD_LOCK:
        _CLOSE_GUARD_STATE["force_close"] = bool(value)


def _discover_lan_dbs(db_dir: Path) -> list[dict[str, str]]:
    """Lista bancos de idioma (`eng_us.db`, `por_br.db`, etc.) próximos a `data/db`."""
    found: list[dict[str, str]] = []
    seen: set[str] = set()
    search_dirs = [db_dir.parent / "loc", db_dir]
    for folder in search_dirs:
        if not folder.is_dir():
            continue
        try:
            for item in sorted(folder.glob("*.db")):
                if not item.is_file():
                    continue
                lower = item.name.lower()
                if lower == "fifa_ng_db.db":
                    continue
                key = str(item.resolve()).lower()
                if key in seen:
                    continue
                seen.add(key)
                found.append(
                    {
                        "name": item.name,
                        "path": str(item),
                        "label": f"{item.name} ({folder.name})",
                    }
                )
        except OSError:
            continue
    return found


def find_sibling_fifa_db(start_path: Path) -> tuple[Path | None, Path | None]:
    """A partir de um arquivo `.db` ou pasta, localiza `fifa_ng_db.db` e `fifa_ng_db-meta.xml`."""
    anchor = start_path.parent if start_path.is_file() else start_path
    candidate_dirs = [
        anchor,
        anchor.parent / "db",
        anchor.parent / "data" / "db",
        anchor / "data" / "db",
        anchor / "Game" / "data" / "db",
    ]
    for cand in candidate_dirs:
        db_file = cand / "fifa_ng_db.db"
        if db_file.is_file():
            meta_file = cand / "fifa_ng_db-meta.xml"
            return db_file, (meta_file if meta_file.is_file() else None)
    return None, None


def _check_fifa_root(root: Path) -> dict[str, Any] | None:
    """Verifica se uma pasta contém `fifa_ng_db.db` e `fifa_ng_db-meta.xml`."""
    candidates = [
        root / "Game" / "data" / "db",
        root / "data" / "db",
        root,
    ]
    for db_dir in candidates:
        db_file = db_dir / "fifa_ng_db.db"
        meta_file = db_dir / "fifa_ng_db-meta.xml"
        if db_file.is_file():
            install_root = root
            if db_dir == root and root.name.lower() == "db" and root.parent.name.lower() == "data":
                install_root = root.parent.parent
            return {
                "install_dir": str(install_root),
                "db_dir": str(db_dir),
                "fifa_path": str(db_file),
                "meta_path": str(meta_file) if meta_file.is_file() else "",
                "meta_exists": meta_file.is_file(),
                "lan_dbs": _discover_lan_dbs(db_dir),
            }
    return None


def _registry_fifa_paths() -> list[Path]:
    """Consulta o Registro do Windows (quando rodando no Windows) para achar o FIFA 14."""
    if sys.platform != "win32":
        return []
    found: list[Path] = []
    try:
        import winreg  # type: ignore[import-not-found]

        keys = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\EA Sports\FIFA 14"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\EA Sports\FIFA 14"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Origin Games\FIFA 14"),
        ]
        for hive, subkey in keys:
            try:
                with winreg.OpenKey(hive, subkey) as k:
                    for val_name in ("Install Dir", "InstallDir", "Path"):
                        try:
                            val, _ = winreg.QueryValueEx(k, val_name)
                            if val:
                                found.append(Path(str(val)))
                        except OSError:
                            continue
            except OSError:
                continue
    except ImportError:
        pass
    return found


def detect_fifa14_installations() -> dict[str, Any]:
    """Procura instalações do FIFA 14 em caminhos comuns do Windows e no Registro."""
    seen: set[str] = set()
    installs: list[dict[str, Any]] = []

    candidates: list[Path] = _registry_fifa_paths()
    if sys.platform == "win32":
        drives = [f"{d}:\\" for d in string.ascii_uppercase[:10] if Path(f"{d}:\\").exists()]
        relative_paths = [
            Path("Program Files (x86)") / "Origin Games" / "FIFA 14",
            Path("Program Files") / "Origin Games" / "FIFA 14",
            Path("Program Files (x86)") / "EA Games" / "FIFA 14",
            Path("Program Files") / "EA Games" / "FIFA 14",
            Path("Program Files (x86)") / "EA Sports" / "FIFA 14",
            Path("Program Files") / "Steam" / "steamapps" / "common" / "FIFA 14",
            Path("Program Files (x86)") / "Steam" / "steamapps" / "common" / "FIFA 14",
            Path("SteamLibrary") / "steamapps" / "common" / "FIFA 14",
            Path("Games") / "FIFA 14",
            Path("Jogos") / "FIFA 14",
            Path("Origin Games") / "FIFA 14",
            Path("EA Games") / "FIFA 14",
            Path("FIFA 14"),
        ]
        for drv in drives:
            base = Path(drv)
            for rel in relative_paths:
                candidates.append(base / rel)

    for root in candidates:
        if not root.is_dir():
            continue
        hit = _check_fifa_root(root)
        if hit and hit["fifa_path"].lower() not in seen:
            seen.add(hit["fifa_path"].lower())
            installs.append(hit)

    docs_dir = detect_documents_fifa_dir()
    return {
        "platform": platform.system(),
        "is_windows": sys.platform == "win32",
        "is_frozen": bool(getattr(sys, "frozen", False)),
        "installs": installs,
        "documents_fifa_dir": str(docs_dir) if docs_dir else None,
        "projects_dir": str(PROJECTS_DIR.resolve()),
        "backups_dir": str(BACKUPS_DIR.resolve()),
        "exports_dir": str(EXPORTS_DIR.resolve()),
    }


def _browse_with_webview(kind: str, initial_dir: str) -> tuple[bool, str | None]:
    """Tenta abrir o diálogo nativo do pywebview (quando rodando no .exe)."""
    try:
        import webview  # type: ignore[import-not-found]
    except ImportError:
        return False, None

    windows = getattr(webview, "windows", [])
    if not windows:
        return False, None
    win = windows[0]
    if kind == "folder":
        res = win.create_file_dialog(webview.FOLDER_DIALOG, directory=initial_dir)
    elif kind == "xml":
        res = win.create_file_dialog(
            webview.OPEN_DIALOG,
            directory=initial_dir,
            file_types=("XML metadata (*.xml)", "Todos os arquivos (*.*)"),
        )
    elif kind == "lan":
        res = win.create_file_dialog(
            webview.OPEN_DIALOG,
            directory=initial_dir,
            file_types=("Banco de idioma / FIFA 14 (*.db)", "Todos os arquivos (*.*)"),
        )
    else:
        res = win.create_file_dialog(
            webview.OPEN_DIALOG,
            directory=initial_dir,
            file_types=("Banco FIFA 14 (*.db)", "Todos os arquivos (*.*)"),
        )
    if res and len(res) > 0:
        return True, str(res[0])
    return True, None


def _browse_with_tkinter(kind: str, initial_dir: str) -> tuple[bool, str | None]:
    """Fallback nativo via tkinter quando rodando no navegador local no Windows."""
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError:
        return False, None

    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
    except tk.TclError:
        pass
    try:
        if kind == "folder":
            path = filedialog.askdirectory(initialdir=initial_dir, title="Selecionar pasta do FIFA 14")
        elif kind == "xml":
            path = filedialog.askopenfilename(
                initialdir=initial_dir,
                title="Selecionar fifa_ng_db-meta.xml",
                filetypes=[("XML metadata", "*.xml"), ("Todos os arquivos", "*.*")],
            )
        elif kind == "lan":
            path = filedialog.askopenfilename(
                initialdir=initial_dir,
                title="Selecionar lan.db (idioma ou banco FIFA 14)",
                filetypes=[("Banco de idioma / FIFA 14", "*.db"), ("Todos os arquivos", "*.*")],
            )
        else:
            path = filedialog.askopenfilename(
                initialdir=initial_dir,
                title="Selecionar fifa_ng_db.db",
                filetypes=[("Banco FIFA 14", "*.db"), ("Todos os arquivos", "*.*")],
            )
        return True, str(path) if path else None
    finally:
        root.destroy()


@router.get("/detect-fifa14")
def api_detect_fifa14() -> dict[str, Any]:
    return detect_fifa14_installations()


@router.post("/browse-file")
def api_browse_file(body: BrowseFileRequest):
    kind = body.kind if body.kind in ("db", "xml", "folder", "lan") else "db"
    initial = ""
    if body.initial_dir:
        p = Path(body.initial_dir).expanduser()
        if p.is_file():
            initial = str(p.parent)
        elif p.is_dir():
            initial = str(p)
    if not initial and kind == "lan":
        detected = detect_fifa14_installations().get("installs", [])
        if detected:
            db_dir = Path(detected[0]["db_dir"])
            loc_dir = db_dir.parent / "loc"
            initial = str(loc_dir if loc_dir.is_dir() else db_dir)
    if not initial:
        initial = str(Path.home())

    if sys.platform != "win32" and not os.environ.get("DISPLAY"):
        return {
            "cancelled": True,
            "unsupported": True,
            "path": None,
            "meta_path": None,
            "fifa_path": None,
            "install_dir": None,
            "mensagem": "O seletor nativo de arquivos funciona diretamente no Windows (no .exe ou servidor local).",
        }

    ok, selected = _browse_with_webview(kind, initial)
    if not ok:
        ok, selected = _browse_with_tkinter(kind, initial)

    if not ok:
        return {
            "cancelled": True,
            "unsupported": True,
            "path": None,
            "meta_path": None,
            "fifa_path": None,
            "install_dir": None,
            "mensagem": "Seletor gráfico indisponível neste ambiente. Cole o caminho manualmente.",
        }

    if not selected:
        return {
            "cancelled": True,
            "unsupported": False,
            "path": None,
            "meta_path": None,
            "fifa_path": None,
            "install_dir": None,
        }

    auto_meta: str | None = None
    auto_fifa: str | None = None
    install_dir: str | None = None
    sel_path = Path(selected)
    if kind in ("db", "lan") and sel_path.is_file():
        sibling_meta = sel_path.parent / "fifa_ng_db-meta.xml"
        stem_meta = sel_path.parent / f"{sel_path.stem}-meta.xml"
        found_db, found_meta = find_sibling_fifa_db(sel_path)
        if sibling_meta.is_file():
            auto_meta = str(sibling_meta)
        elif stem_meta.is_file():
            auto_meta = str(stem_meta)
        elif found_meta is not None:
            auto_meta = str(found_meta)
        if found_db is not None:
            auto_fifa = str(found_db)
    elif kind == "folder" and sel_path.is_dir():
        hit = _check_fifa_root(sel_path)
        if hit:
            auto_fifa = hit["fifa_path"]
            auto_meta = hit["meta_path"] or None
            install_dir = hit["install_dir"]

    return {
        "cancelled": False,
        "unsupported": False,
        "path": selected,
        "meta_path": auto_meta,
        "fifa_path": auto_fifa,
        "install_dir": install_dir,
    }


@router.post("/open-folder")
def api_open_folder(body: OpenFolderRequest):
    target_path: Path | None = None
    if body.target == "projects":
        PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
        target_path = PROJECTS_DIR
    elif body.target == "backups":
        BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
        target_path = (BACKUPS_DIR / body.project_id) if (body.project_id and SAFE_PROJECT_ID.match(body.project_id)) else BACKUPS_DIR
        target_path.mkdir(parents=True, exist_ok=True)
    elif body.target == "exports":
        EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
        target_path = EXPORTS_DIR
    elif body.target == "documents_fifa":
        target_path = detect_documents_fifa_dir()
    elif body.target == "project_assets":
        if body.project_id and SAFE_PROJECT_ID.match(body.project_id):
            target_path = PROJECTS_DIR / f"{body.project_id}_assets"
            target_path.mkdir(parents=True, exist_ok=True)
    elif body.target == "custom" and body.path:
        candidate = Path(body.path).expanduser()
        target_path = candidate.parent if candidate.is_file() else candidate

    if target_path is None or not target_path.is_dir():
        return JSONResponse(
            status_code=404,
            content={"detail": [{"campo": "pasta", "mensagem": "Pasta ainda não encontrada neste computador."}]},
        )

    resolved = str(target_path.resolve())
    if sys.platform == "win32" and hasattr(os, "startfile"):
        try:
            os.startfile(resolved)  # type: ignore[attr-defined]
            return {"opened": True, "path": resolved}
        except OSError as exc:
            return JSONResponse(
                status_code=500,
                content={"detail": [{"campo": "pasta", "mensagem": f"Não foi possível abrir o Explorador: {exc}"}]},
            )

    return {
        "opened": False,
        "path": resolved,
        "mensagem": "Abertura direta no Explorador disponível apenas no Windows.",
    }


@router.post("/close-guard")
def api_system_close_guard(body: CloseGuardRequest) -> dict[str, Any]:
    """Sincroniza com o launcher desktop se há edição ativa ou alterações não salvas."""
    with _CLOSE_GUARD_LOCK:
        _CLOSE_GUARD_STATE["should_confirm"] = bool(body.should_confirm)
        _CLOSE_GUARD_STATE["has_unsaved"] = bool(body.has_unsaved)
        _CLOSE_GUARD_STATE["project_name"] = (body.project_name or "").strip()
        _CLOSE_GUARD_STATE["locale"] = (body.locale or "pt-BR").strip()
        if not body.should_confirm:
            _CLOSE_GUARD_STATE["force_close"] = False
    return {"ok": True}


@router.post("/exit")
def api_system_exit() -> dict[str, Any]:
    """Fecha a janela desktop (`pywebview`) com segurança quando rodando no `.exe`."""
    set_force_close(True)

    try:
        import webview  # type: ignore[import-not-found]
    except ImportError:
        return {
            "exited": False,
            "in_desktop": False,
            "mensagem": "Você está no navegador. Feche a aba do navegador para sair.",
        }

    windows = list(getattr(webview, "windows", []) or [])
    if not windows:
        return {
            "exited": False,
            "in_desktop": False,
            "mensagem": "Aplicativo web ativo no navegador. Feche a aba para sair.",
        }

    def _close_windows() -> None:
        set_force_close(True)
        for win in windows:
            try:
                win.destroy()
            except Exception:
                pass

    timer = threading.Timer(0.15, _close_windows)
    timer.daemon = True
    timer.start()
    return {
        "exited": True,
        "in_desktop": True,
        "mensagem": "Encerrando o FIFA 14 Studio...",
    }

