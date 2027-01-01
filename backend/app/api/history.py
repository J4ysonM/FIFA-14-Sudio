"""Rotas FastAPI para consulta de histórico e Desfazer (Undo LIFO)."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from backend.app.api.players import get_project_db
from backend.app.services.history_service import (
    HistoryServiceError,
    get_history_summary,
    undo_last,
    undo_to_entry,
)

router = APIRouter(prefix="/api/projects/{project_id}/history", tags=["history"])


def _err(exc: HistoryServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": [{"campo": exc.campo, "mensagem": exc.mensagem}]},
    )


@router.get("")
def api_get_history(
    project_id: str,
    limit: int = Query(100, ge=1, le=300),
    search: str = Query(""),
    conn: sqlite3.Connection = Depends(get_project_db),
):
    return get_history_summary(conn, limit=limit, search=search)


@router.post("/undo")
def api_undo_last(
    project_id: str,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return undo_last(conn)
    except HistoryServiceError as exc:
        return _err(exc)


@router.post("/undo-to/{entry_id}")
def api_undo_to(
    project_id: str,
    entry_id: int,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return undo_to_entry(conn, entry_id)
    except HistoryServiceError as exc:
        return _err(exc)
