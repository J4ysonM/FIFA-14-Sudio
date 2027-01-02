"""Rotas FastAPI para exportação e importação segura de pacotes de mod (`.fifa14mod.zip`)."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from backend.app.api.players import PROJECTS_DIR, get_project_db
from backend.app.services.modpack_service import (
    MAX_PACK_BYTES,
    ModpackError,
    export_modpack,
    import_modpack,
)

router = APIRouter(prefix="/api/projects/{project_id}/modpack", tags=["modpack"])


class ExportModpackRequest(BaseModel):
    nome: str = Field("", max_length=100)
    autor: str = Field("", max_length=80)
    descricao: str = Field("", max_length=500)
    incluir_jogadores: bool = True
    incluir_clubes_ligas: bool = True
    incluir_taticas: bool = True
    incluir_idioma: bool = True
    incluir_compdata: bool = True
    incluir_graficos: bool = True


def _err_resp(exc: ModpackError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": [{"campo": "modpack", "mensagem": exc.mensagem}]},
    )


@router.post("/export")
def api_export_modpack(
    project_id: str,
    body: ExportModpackRequest | None = None,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    req = body or ExportModpackRequest()
    try:
        filename, blob, _manifest = export_modpack(
            conn,
            project_id,
            name=req.nome,
            author=req.autor,
            description=req.descricao,
            include_players=req.incluir_jogadores,
            include_clubs_leagues=req.incluir_clubes_ligas,
            include_world=req.incluir_taticas,
            include_lang=req.incluir_idioma,
            include_compdata=req.incluir_compdata,
            include_graphics=req.incluir_graficos,
            projects_dir=PROJECTS_DIR,
        )
    except ModpackError as exc:
        return _err_resp(exc)

    return Response(
        content=blob,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Modpack-Filename": filename,
        },
    )


@router.post("/import")
async def api_import_modpack(
    project_id: str,
    file: UploadFile = File(...),
    dry_run: bool = Form(True),
    overwrite: bool = Form(True),
    incluir_jogadores: bool = Form(True),
    incluir_clubes_ligas: bool = Form(True),
    incluir_taticas: bool = Form(True),
    incluir_idioma: bool = Form(True),
    incluir_compdata: bool = Form(True),
    incluir_graficos: bool = Form(True),
    conn: sqlite3.Connection = Depends(get_project_db),
):
    raw = await file.read(MAX_PACK_BYTES + 1)
    if not raw or len(raw) > MAX_PACK_BYTES:
        return JSONResponse(
            status_code=422,
            content={"detail": [{"campo": "file", "mensagem": "Envie um pacote .zip válido de até 150 MB."}]},
        )
    try:
        return import_modpack(
            conn,
            project_id,
            raw,
            dry_run=dry_run,
            overwrite=overwrite,
            include_players=incluir_jogadores,
            include_clubs_leagues=incluir_clubes_ligas,
            include_world=incluir_taticas,
            include_lang=incluir_idioma,
            include_compdata=incluir_compdata,
            include_graphics=incluir_graficos,
            projects_dir=PROJECTS_DIR,
        )
    except ModpackError as exc:
        return _err_resp(exc)
