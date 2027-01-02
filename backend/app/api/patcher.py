"""Rotas FastAPI para o Patcher seguro (prévia, aplicação, exportação e rollback)."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.app.api.players import PROJECT_ROOT, get_project_db
from backend.app.core.safety import SafetyError, list_backups, restore_backup
from backend.app.services.bh_regenerator import (
    BhRegeneratorError,
    list_bh_backups,
    regenerate_bh_files,
    restore_bh_backup,
    scan_bh_status,
)
from backend.app.services.crash_analyzer import (
    MAX_LOG_READ_BYTES,
    analyze_crash_and_career,
    apply_career_auto_fixes,
    discover_crash_logs,
)
from backend.app.services.patcher import (
    PatcherError,
    apply_patch_to_game,
    build_patch_plan,
    export_patch_copy,
)

_DATA_DIR = os.environ.get("FIFA14_STUDIO_DATA_DIR")
_BASE_DATA = Path(_DATA_DIR) if _DATA_DIR else PROJECT_ROOT
BACKUPS_DIR = _BASE_DATA / "backups"
EXPORTS_DIR = _BASE_DATA / "exports"

router = APIRouter(prefix="/api/projects/{project_id}/patch", tags=["patch"])


class ApplyPatchRequest(BaseModel):
    limpar_squads: bool = Field(True, description="Arquiva e limpa Squads* em Documentos/FIFA 14")
    rotulo_backup: str = Field("Backup automático pré-patch", max_length=120)


class AnalyzeCrashRequest(BaseModel):
    texto: str | None = Field(default=None, max_length=250_000)
    caminho_log: str | None = Field(default=None, max_length=1024)


class AutoFixCrashRequest(BaseModel):
    codigos: list[str] | None = Field(default=None, max_length=32)


class RegenerateBhRequest(BaseModel):
    ignore_db: bool = True
    remove_conflicts: bool = True
    remove_corrupt: bool = True
    remove_duplicates: bool = True
    rebuild_from_big: bool = False


@router.get("/preview")
def api_patch_preview(
    project_id: str,
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    try:
        plan = build_patch_plan(conn, project_id=project_id)
        # Não expõe arrays brutos internos na resposta da prévia
        plan.pop("edits", None)
        plan.pop("gfx_ops", None)
        plan.pop("lang_batches", None)
        return plan
    except PatcherError as exc:
        return JSONResponse(  # type: ignore[return-value]
            status_code=exc.status_code,
            content={"detail": [{"campo": "patch", "mensagem": exc.mensagem}]},
        )


@router.post("/apply")
def api_patch_apply(
    project_id: str,
    body: ApplyPatchRequest,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return apply_patch_to_game(
            conn=conn,
            project_id=project_id,
            backup_root=BACKUPS_DIR,
            clean_squads=body.limpar_squads,
            label=body.rotulo_backup.strip() or "Backup automático pré-patch",
        )
    except PatcherError as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": [{"campo": "patch", "mensagem": exc.mensagem}]},
        )


@router.post("/export")
def api_patch_export(
    project_id: str,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return export_patch_copy(
            conn=conn,
            project_id=project_id,
            exports_root=EXPORTS_DIR,
        )
    except PatcherError as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": [{"campo": "patch", "mensagem": exc.mensagem}]},
        )


@router.get("/backups")
def api_list_backups(project_id: str):
    try:
        return list_backups(BACKUPS_DIR, project_id)
    except SafetyError as exc:
        return JSONResponse(
            status_code=422,
            content={"detail": [{"campo": "backup", "mensagem": str(exc)}]},
        )


@router.post("/backups/{backup_id}/restore")
def api_restore_backup(
    project_id: str,
    backup_id: str,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    from backend.app.services.fifa14_assets import invalidate_game_index_cache

    try:
        res = restore_backup(BACKUPS_DIR, project_id, backup_id)
    except SafetyError as exc:
        return JSONResponse(
            status_code=422,
            content={"detail": [{"campo": "backup", "mensagem": str(exc)}]},
        )

    conn.execute(
        "UPDATE project_meta SET source_db_sha256 = ?, updated_at = datetime('now') WHERE id = 1",
        (res["sha256"],),
    )
    try:
        conn.execute("DELETE FROM gfx_exports")
    except sqlite3.Error:
        pass
    invalidate_game_index_cache()
    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, message, details_json)
        VALUES ('restauracao_backup', 'project', ?, ?)
        """,
        (
            f"Backup '{backup_id}' restaurado no jogo.",
            json.dumps(res, ensure_ascii=False),
        ),
    )
    conn.commit()
    return res


@router.get("/crash-logs")
def api_crash_logs_scan(
    project_id: str,
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    """Executa diagnóstico preventivo do Modo Carreira e lista logs/dumps encontrados."""
    return analyze_crash_and_career(conn, studio_data_dir=_BASE_DATA)


@router.post("/analyze-crash")
def api_analyze_crash_text_or_path(
    project_id: str,
    body: AnalyzeCrashRequest,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    """Analisa um texto de erro colado ou um arquivo de log detectado automaticamente."""
    if body.caminho_log:
        allowed = {
            str(Path(item["caminho"]).resolve()): item
            for item in discover_crash_logs(conn, studio_data_dir=_BASE_DATA)
        }
        resolved_req = str(Path(body.caminho_log).resolve())
        meta = allowed.get(resolved_req)
        if meta is None:
            return JSONResponse(
                status_code=403,
                content={
                    "detail": [
                        {
                            "campo": "caminho_log",
                            "mensagem": "Por segurança, selecione apenas um log detectado ou envie o arquivo diretamente.",
                        }
                    ]
                },
            )
        target = Path(resolved_req)
        try:
            raw_bytes = target.read_bytes()[:MAX_LOG_READ_BYTES]
        except OSError as exc:
            return JSONResponse(
                status_code=422,
                content={"detail": [{"campo": "caminho_log", "mensagem": f"Falha ao ler arquivo: {exc}"}]},
            )
        return analyze_crash_and_career(
            conn,
            log_bytes=raw_bytes,
            log_name=meta["nome"],
            log_origin=meta["origem"],
            studio_data_dir=_BASE_DATA,
        )

    if body.texto is not None and body.texto.strip():
        return analyze_crash_and_career(
            conn,
            log_text=body.texto,
            log_name="texto_colado.txt",
            log_origin="paste",
            studio_data_dir=_BASE_DATA,
        )

    return analyze_crash_and_career(conn, studio_data_dir=_BASE_DATA)


@router.post("/analyze-crash/upload")
async def api_analyze_crash_upload(
    project_id: str,
    file: UploadFile = File(...),
    conn: sqlite3.Connection = Depends(get_project_db),
):
    """Analisa um arquivo `.dmp`, `.log` ou `.txt` enviado pelo usuário."""
    data = await file.read()
    if not data:
        return JSONResponse(
            status_code=422,
            content={"detail": [{"campo": "file", "mensagem": "Arquivo de log vazio."}]},
        )
    if len(data) > MAX_LOG_READ_BYTES:
        data = data[:MAX_LOG_READ_BYTES]
    safe_name = Path(file.filename or "crash_log.txt").name
    return analyze_crash_and_career(
        conn,
        log_bytes=data,
        log_name=safe_name,
        log_origin="upload",
        studio_data_dir=_BASE_DATA,
    )


@router.post("/crash-autofix")
def api_crash_autofix(
    project_id: str,
    body: AutoFixCrashRequest | None = None,
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    """Aplica correções automáticas seguras e reversíveis no banco do projeto."""
    codigos = body.codigos if body is not None else None
    return apply_career_auto_fixes(
        conn,
        codes=codigos,
        studio_data_dir=_BASE_DATA,
    )


@router.get("/bh/scan")
def api_bh_scan(
    project_id: str,
    ignore_db: bool = True,
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    """Inspeciona arquivos `.bh`/`.big` e conflitos com arquivos soltos em `data/`."""
    return scan_bh_status(conn, ignore_db=ignore_db)


@router.post("/bh/regenerate")
def api_bh_regenerate(
    project_id: str,
    body: RegenerateBhRequest | None = None,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    """Regenera os arquivos `.bh` do FIFA 14 com backup SHA-256 e troca atômica."""
    req = body or RegenerateBhRequest()
    try:
        return regenerate_bh_files(
            conn,
            project_id=project_id,
            backup_root=BACKUPS_DIR,
            ignore_db=req.ignore_db,
            remove_conflicts=req.remove_conflicts,
            remove_corrupt=req.remove_corrupt,
            remove_duplicates=req.remove_duplicates,
            rebuild_from_big=req.rebuild_from_big,
        )
    except BhRegeneratorError as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": [{"campo": "bh", "mensagem": exc.mensagem}]},
        )


@router.get("/bh/backups")
def api_bh_list_backups(project_id: str) -> list[dict[str, Any]]:
    """Lista backups específicos criados pelo Regenerador de `.bh`."""
    return list_bh_backups(BACKUPS_DIR, project_id)


@router.post("/bh/backups/{backup_id}/restore")
def api_bh_restore_backup(
    project_id: str,
    backup_id: str,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    """Restaura um backup de `.bh` verificando a integridade por SHA-256."""
    try:
        return restore_bh_backup(
            conn,
            project_id=project_id,
            backup_root=BACKUPS_DIR,
            backup_id=backup_id,
        )
    except BhRegeneratorError as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": [{"campo": "bh_backup", "mensagem": exc.mensagem}]},
        )

