"""Rotas FastAPI para inspeção, edição, validação e gravação segura de `compdata`."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.app.api.players import PROJECT_ROOT, get_project_db
from backend.app.services.compdata_service import (
    MAX_COMPDATA_BYTES,
    CompdataError,
    apply_compdata_to_game,
    get_compdata_file,
    list_compdata_backups,
    list_compdata_files,
    restore_compdata_backup,
    save_compdata_file,
    shift_schedule_days,
    sync_compdata_from_game,
    validate_compdata,
)

_DATA_DIR = os.environ.get("FIFA14_STUDIO_DATA_DIR")
_BASE_DATA = Path(_DATA_DIR) if _DATA_DIR else PROJECT_ROOT
BACKUPS_DIR = _BASE_DATA / "backups"

router = APIRouter(prefix="/api/projects/{project_id}/compdata", tags=["compdata"])


class SaveCompdataRequest(BaseModel):
    content: str = Field(..., max_length=MAX_COMPDATA_BYTES)


class ShiftScheduleRequest(BaseModel):
    day_delta: int = Field(..., ge=-180, le=180)
    compobjid: int | None = None


def _err_resp(exc: CompdataError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": [{"campo": "compdata", "mensagem": exc.mensagem}]},
    )


@router.get("/files")
def api_list_compdata_files(
    project_id: str,
    conn: sqlite3.Connection = Depends(get_project_db),
) -> list[dict[str, Any]]:
    return list_compdata_files(conn)


@router.post("/sync")
def api_sync_compdata(
    project_id: str,
    force: bool = False,
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    return sync_compdata_from_game(conn, force=force)


@router.get("/files/{filename}")
def api_get_compdata_file(
    project_id: str,
    filename: str,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return get_compdata_file(conn, filename)
    except CompdataError as exc:
        return _err_resp(exc)


@router.put("/files/{filename}")
def api_save_compdata_file(
    project_id: str,
    filename: str,
    body: SaveCompdataRequest,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return save_compdata_file(conn, filename, body.content)
    except CompdataError as exc:
        return _err_resp(exc)


@router.post("/upload")
async def api_upload_compdata_file(
    project_id: str,
    file: UploadFile = File(...),
    conn: sqlite3.Connection = Depends(get_project_db),
):
    raw = await file.read(MAX_COMPDATA_BYTES + 1)
    if not raw or len(raw) > MAX_COMPDATA_BYTES:
        return JSONResponse(
            status_code=422,
            content={"detail": [{"campo": "file", "mensagem": "Envie um arquivo .txt válido de até 10 MB."}]},
        )
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin1", errors="replace")
    safe_name = Path(file.filename or "").name.lower()
    try:
        return save_compdata_file(conn, safe_name, text, source_origin="upload")
    except CompdataError as exc:
        return _err_resp(exc)


@router.post("/schedule/shift")
def api_shift_schedule(
    project_id: str,
    body: ShiftScheduleRequest,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return shift_schedule_days(
            conn,
            day_delta=body.day_delta,
            compobjid=body.compobjid,
        )
    except CompdataError as exc:
        return _err_resp(exc)


@router.get("/validate")
def api_validate_compdata(
    project_id: str,
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    return validate_compdata(conn)


@router.post("/apply")
def api_apply_compdata(
    project_id: str,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return apply_compdata_to_game(
            conn,
            project_id=project_id,
            backup_root=BACKUPS_DIR,
        )
    except CompdataError as exc:
        return _err_resp(exc)


@router.get("/backups")
def api_list_compdata_backups(project_id: str) -> list[dict[str, Any]]:
    return list_compdata_backups(BACKUPS_DIR, project_id)


@router.post("/backups/{backup_id}/restore")
def api_restore_compdata_backup(
    project_id: str,
    backup_id: str,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return restore_compdata_backup(
            conn,
            project_id=project_id,
            backup_root=BACKUPS_DIR,
            backup_id=backup_id,
        )
    except CompdataError as exc:
        return _err_resp(exc)
