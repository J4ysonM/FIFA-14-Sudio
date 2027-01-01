"""Rotas FastAPI para transferências, gestão de elenco, criação manual e duplicação de jogadores."""

from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.app.api.players import get_project_db
from backend.app.services.transfers_service import (
    TransferServiceError,
    add_player_to_club,
    create_manual_player,
    duplicate_player,
    remove_player_from_club,
    transfer_player,
    update_squad_member,
)

router = APIRouter(prefix="/api/projects/{project_id}", tags=["transfers", "squad"])


def _err(exc: TransferServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": [{"campo": exc.campo, "mensagem": exc.mensagem}]},
    )


class AddSquadMemberRequest(BaseModel):
    playerid: int
    jerseynumber: int | None = Field(None, ge=1, le=99)
    position: int = Field(28, ge=0, le=29)
    is_captain: bool = False


class UpdateSquadMemberRequest(BaseModel):
    jerseynumber: int | None = Field(None, ge=1, le=99)
    position: int | None = Field(None, ge=0, le=29)
    is_captain: bool | None = None


class TransferRequest(BaseModel):
    playerid: int
    from_teamid: int | None = None
    to_teamid: int
    jerseynumber: int | None = Field(None, ge=1, le=99)
    position: int = Field(28, ge=0, le=29)
    is_captain: bool = False


class DuplicatePlayerRequest(BaseModel):
    nome: str | None = Field(None, max_length=60)
    target_teamid: int | None = None
    copiar_clube: bool = True


@router.post("/clubs/{teamid}/squad", status_code=201)
def api_add_squad_member(
    project_id: str,
    teamid: int,
    body: AddSquadMemberRequest,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return add_player_to_club(
            conn=conn,
            teamid=teamid,
            playerid=body.playerid,
            jerseynumber=body.jerseynumber,
            position=body.position,
            is_captain=body.is_captain,
        )
    except TransferServiceError as exc:
        return _err(exc)


@router.patch("/clubs/{teamid}/squad/{playerid}")
def api_update_squad_member(
    project_id: str,
    teamid: int,
    playerid: int,
    body: UpdateSquadMemberRequest,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return update_squad_member(
            conn=conn,
            teamid=teamid,
            playerid=playerid,
            jerseynumber=body.jerseynumber,
            position=body.position,
            is_captain=body.is_captain,
        )
    except TransferServiceError as exc:
        return _err(exc)


@router.delete("/clubs/{teamid}/squad/{playerid}")
def api_remove_squad_member(
    project_id: str,
    teamid: int,
    playerid: int,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return remove_player_from_club(conn, teamid, playerid)
    except TransferServiceError as exc:
        return _err(exc)


@router.post("/transfers")
def api_transfer_player(
    project_id: str,
    body: TransferRequest,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return transfer_player(
            conn=conn,
            playerid=body.playerid,
            to_teamid=body.to_teamid,
            from_teamid=body.from_teamid,
            jerseynumber=body.jerseynumber,
            position=body.position,
            is_captain=body.is_captain,
        )
    except TransferServiceError as exc:
        return _err(exc)


@router.post("/players/manual", status_code=201)
def api_create_manual_player(
    project_id: str,
    payload: dict[str, Any],
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return create_manual_player(conn, payload)
    except TransferServiceError as exc:
        return _err(exc)


@router.post("/players/{playerid}/duplicate", status_code=201)
def api_duplicate_player(
    project_id: str,
    playerid: int,
    body: DuplicatePlayerRequest,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return duplicate_player(
            conn=conn,
            source_playerid=playerid,
            new_commonname=body.nome,
            target_teamid=body.target_teamid,
            copy_club=body.copiar_clube,
        )
    except TransferServiceError as exc:
        return _err(exc)
