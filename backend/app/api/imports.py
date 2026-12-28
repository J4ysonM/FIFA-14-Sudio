"""Rotas FastAPI para importação CSV em massa e geração procedural de jogadores."""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.app.api.players import get_project_db
from backend.app.services.csv_importer import (
    commit_generated_batch,
    import_csv,
    preview_csv,
)
from backend.app.services.player_generator import generate_batch, generate_player

router = APIRouter(prefix="/api/projects/{project_id}", tags=["import", "generate"])


class GeneratePlayerRequest(BaseModel):
    nacionalidade: int | str = Field(54, description="ID ou nome da nação (ex: 54 ou 'Brasil')")
    posicao: int = Field(25, ge=0, le=27)
    idade: int | None = Field(None, ge=15, le=42)
    nivel: Literal["promessa", "rotacao", "estrela"] = "promessa"
    estilo_opcional: str | None = None


class GenerateBatchRequest(BaseModel):
    quantidade: int = Field(10, ge=1, le=500)
    distribuicao: dict[str, int] = Field(
        default_factory=lambda: {"promessa": 40, "rotacao": 40, "estrela": 20}
    )
    nacionalidade: int | str | None = None
    posicao: int | None = Field(None, ge=0, le=27)
    estilo_opcional: str | None = None


class CommitBatchRequest(BaseModel):
    jogadores: list[dict[str, Any]] = Field(..., min_length=1)


def _parse_mapping_json(mapping_raw: str) -> tuple[dict[str, str] | None, JSONResponse | None]:
    try:
        parsed = json.loads(mapping_raw)
    except json.JSONDecodeError:
        return None, JSONResponse(
            status_code=422,
            content={"detail": [{"campo": "mapping", "mensagem": "JSON de mapeamento inválido."}]},
        )
    if not isinstance(parsed, dict) or not parsed:
        return None, JSONResponse(
            status_code=422,
            content={"detail": [{"campo": "mapping", "mensagem": "Mapeamento deve ser um objeto JSON não vazio."}]},
        )
    return {str(k): str(v) for k, v in parsed.items()}, None


@router.post("/import/preview")
async def import_csv_preview(
    project_id: str,
    file: UploadFile = File(...),
    mapping: str = Form(...),
    conn: sqlite3.Connection = Depends(get_project_db),
):
    """Dry-run: retorna 10 primeiras linhas convertidas e até 20 erros sem gravar."""
    mapping_dict, err_resp = _parse_mapping_json(mapping)
    if err_resp is not None or mapping_dict is None:
        return err_resp

    raw_bytes = await file.read()
    return preview_csv(raw_bytes, mapping_dict, conn)


@router.post("/import/csv")
async def import_csv_commit(
    project_id: str,
    file: UploadFile = File(...),
    mapping: str = Form(...),
    conn: sqlite3.Connection = Depends(get_project_db),
):
    """Importa todos os jogadores válidos do CSV em transação única."""
    mapping_dict, err_resp = _parse_mapping_json(mapping)
    if err_resp is not None or mapping_dict is None:
        return err_resp

    raw_bytes = await file.read()
    return import_csv(raw_bytes, mapping_dict, conn)


@router.post("/generate/player")
def generate_single_player(
    project_id: str,
    body: GeneratePlayerRequest,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    """Gera um jogador procedural completo para revisão (NÃO grava no banco)."""
    try:
        return generate_player(
            nacionalidade=body.nacionalidade,
            posicao=body.posicao,
            idade=body.idade,
            nivel=body.nivel,
            estilo_opcional=body.estilo_opcional,
            conn=conn,
        )
    except ValueError as exc:
        return JSONResponse(
            status_code=422,
            content={"detail": [{"campo": "body", "mensagem": str(exc)}]},
        )


@router.post("/generate/batch")
def generate_players_batch(
    project_id: str,
    body: GenerateBatchRequest,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    """Gera uma lista de jogadores segundo a distribuição pedida (NÃO grava no banco)."""
    try:
        jogadores = generate_batch(
            quantidade=body.quantidade,
            distribuicao=body.distribuicao,
            nacionalidade=body.nacionalidade,
            posicao=body.posicao,
            estilo_opcional=body.estilo_opcional,
            conn=conn,
        )
        return {"quantidade": len(jogadores), "jogadores": jogadores}
    except ValueError as exc:
        return JSONResponse(
            status_code=422,
            content={"detail": [{"campo": "body", "mensagem": str(exc)}]},
        )


@router.post("/generate/batch/commit")
def commit_generated_players_batch(
    project_id: str,
    body: CommitBatchRequest,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    """Grava no SQLite a lista de jogadores gerados e aprovados pelo usuário."""
    return commit_generated_batch(body.jogadores, conn)
