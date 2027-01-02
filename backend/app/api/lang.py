"""Rotas FastAPI para leitura e edição de nomes nos arquivos de idioma do FIFA 14 (`data/loc/*.db`)."""

from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.app.api.players import get_project_db
from backend.app.services.lang_service import (
    LangServiceError,
    delete_lang_override,
    discover_project_lang_dbs,
    list_lang_strings,
    sync_project_names_to_lang,
    upsert_lang_override,
)

router = APIRouter(prefix="/api/projects/{project_id}/lang", tags=["lang"])


class LangOverrideRequest(BaseModel):
    lang_db_path: str = Field(..., min_length=1, max_length=1024)
    hashid: int = Field(..., ge=0, le=4294967295)
    new_text: str = Field(..., min_length=1, max_length=256)
    stringid: str = Field("", max_length=256)
    original_text: str = Field("", max_length=256)


class LangSyncRequest(BaseModel):
    lang_db_path: str = Field(..., min_length=1, max_length=1024)
    apenas_modificados: bool = Field(True)


def _err(exc: LangServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": [{"campo": "idioma", "mensagem": exc.mensagem}]},
    )


@router.get("/files")
def api_list_lang_files(
    project_id: str,
    conn: sqlite3.Connection = Depends(get_project_db),
) -> list[dict[str, Any]]:
    """Lista bancos de idioma detectados na instalação do FIFA 14 deste projeto."""
    return discover_project_lang_dbs(conn)


@router.get("/strings")
def api_list_lang_strings(
    project_id: str,
    lang_db_path: str = Query(..., min_length=1),
    search: str = Query(""),
    category: str = Query("todos"),
    only_modified: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=10, le=200),
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return list_lang_strings(
            conn,
            lang_db_path=lang_db_path,
            search=search,
            category=category,
            only_modified=only_modified,
            page=page,
            page_size=page_size,
        )
    except LangServiceError as exc:
        return _err(exc)


@router.put("/strings")
def api_save_lang_string(
    project_id: str,
    body: LangOverrideRequest,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return upsert_lang_override(
            conn,
            lang_db_path=body.lang_db_path,
            hashid=body.hashid,
            new_text=body.new_text,
            stringid=body.stringid,
            original_text=body.original_text,
        )
    except LangServiceError as exc:
        return _err(exc)


@router.delete("/strings/{hashid}")
def api_delete_lang_string(
    project_id: str,
    hashid: int,
    lang_db_path: str = Query(..., min_length=1),
    conn: sqlite3.Connection = Depends(get_project_db),
):
    return delete_lang_override(conn, lang_db_path=lang_db_path, hashid=hashid)


@router.post("/sync")
def api_sync_lang_strings(
    project_id: str,
    body: LangSyncRequest,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return sync_project_names_to_lang(
            conn,
            lang_db_path=body.lang_db_path,
            only_modified_entities=body.apenas_modificados,
        )
    except LangServiceError as exc:
        return _err(exc)
