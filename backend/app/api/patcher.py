"""Rotas FastAPI para o Patcher seguro (prévia, aplicação, exportação e rollback)."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.app.api.players import PROJECT_ROOT, get_project_db
from backend.app.core.safety import SafetyError, list_backups, restore_backup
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


@router.get("/preview")
def api_patch_preview(
    project_id: str,
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    try:
        plan = build_patch_plan(conn)
        # Não expõe o array bruto interno `edits` na resposta da prévia
        plan.pop("edits", None)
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
