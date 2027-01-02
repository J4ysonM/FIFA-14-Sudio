"""Rotas FastAPI para Estádios, Treinadores e Formações/Táticas do FIFA 14."""

from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.app.api.players import get_project_db
from backend.app.services.world_service import (
    WorldServiceError,
    assign_stadium_to_club,
    create_formation,
    create_manager,
    create_stadium,
    ensure_world_tables,
    list_formations,
    list_managers,
    list_stadiums,
    sync_world_from_t3db,
    update_formation,
    update_manager,
    update_stadium,
)

router = APIRouter(prefix="/api/projects/{project_id}/world", tags=["world"])


class StadiumPayload(BaseModel):
    stadiumid: int | None = Field(default=None, ge=1)
    name: str = Field(..., min_length=1, max_length=120)
    capacity: int = Field(default=30000, ge=0, le=200000)
    nationid: int | None = None
    yearbuilt: int = Field(default=2013, ge=1850, le=2050)


class AssignStadiumRequest(BaseModel):
    teamid: int = Field(..., ge=1)


class ManagerPayload(BaseModel):
    managerid: int | None = Field(default=None, ge=1)
    firstname: str = Field(default="", max_length=80)
    surname: str = Field(default="", max_length=80)
    commonname: str = Field(default="", max_length=80)
    nationality: int | None = None
    teamid: int | None = None
    headassetid: int = Field(default=0, ge=0)
    suitcode: int = Field(default=0, ge=0, le=50)
    skintypecode: int = Field(default=1, ge=1, le=10)


class FormationPositionPayload(BaseModel):
    slot: int = Field(..., ge=0, le=10)
    position: int = Field(..., ge=0, le=27)
    x: float = Field(..., ge=0.0, le=1.0)
    y: float = Field(..., ge=0.0, le=1.0)


class FormationPayload(BaseModel):
    formationid: int | None = Field(default=None, ge=1)
    formationname: str = Field(..., min_length=1, max_length=100)
    teamid: int | None = None
    positions: list[FormationPositionPayload] | None = None
    buildupspeed: int = Field(default=50, ge=1, le=100)
    builduppassing: int = Field(default=50, ge=1, le=100)
    chancecreationpassing: int = Field(default=50, ge=1, le=100)
    chancecreationcrossing: int = Field(default=50, ge=1, le=100)
    chancecreationshooting: int = Field(default=50, ge=1, le=100)
    defencepressure: int = Field(default=50, ge=1, le=100)
    defenceaggression: int = Field(default=50, ge=1, le=100)
    defenceteamwidth: int = Field(default=50, ge=1, le=100)
    defencedefenderline: int = Field(default=50, ge=1, le=100)


def _err(exc: WorldServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": [{"campo": exc.campo, "mensagem": exc.mensagem}]},
    )


@router.get("/summary")
def api_world_summary(
    project_id: str,
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    ensure_world_tables(conn)
    return {
        "stadiums": int(conn.execute("SELECT COUNT(*) FROM stadiums").fetchone()[0]),
        "managers": int(conn.execute("SELECT COUNT(*) FROM managers").fetchone()[0]),
        "formations": int(conn.execute("SELECT COUNT(*) FROM formations").fetchone()[0]),
        "nations": [
            {"nationid": int(r["nationid"]), "nationname": str(r["nationname"])}
            for r in conn.execute("SELECT nationid, nationname FROM nations ORDER BY nationname ASC").fetchall()
        ],
        "teams": [
            {"teamid": int(r["teamid"]), "teamname": str(r["teamname"]), "homestadium": r["homestadium"]}
            for r in conn.execute("SELECT teamid, teamname, homestadium FROM teams ORDER BY teamname ASC").fetchall()
        ],
    }


@router.post("/sync")
def api_world_sync(
    project_id: str,
    force: bool = Query(False),
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    return sync_world_from_t3db(conn, force=force)


@router.get("/stadiums")
def api_list_stadiums(
    project_id: str,
    search: str = Query(""),
    limit: int = Query(200, ge=1, le=500),
    conn: sqlite3.Connection = Depends(get_project_db),
) -> list[dict[str, Any]]:
    return list_stadiums(conn, search=search, limit=limit)


@router.post("/stadiums")
def api_create_stadium(
    project_id: str,
    body: StadiumPayload,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return create_stadium(conn, body.model_dump())
    except WorldServiceError as exc:
        return _err(exc)


@router.put("/stadiums/{stadiumid}")
def api_update_stadium(
    project_id: str,
    stadiumid: int,
    body: StadiumPayload,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return update_stadium(conn, stadiumid, body.model_dump())
    except WorldServiceError as exc:
        return _err(exc)


@router.post("/stadiums/{stadiumid}/assign-club")
def api_assign_stadium(
    project_id: str,
    stadiumid: int,
    body: AssignStadiumRequest,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return assign_stadium_to_club(conn, stadiumid, body.teamid)
    except WorldServiceError as exc:
        return _err(exc)


@router.get("/managers")
def api_list_managers(
    project_id: str,
    search: str = Query(""),
    limit: int = Query(200, ge=1, le=500),
    conn: sqlite3.Connection = Depends(get_project_db),
) -> list[dict[str, Any]]:
    return list_managers(conn, search=search, limit=limit)


@router.post("/managers")
def api_create_manager(
    project_id: str,
    body: ManagerPayload,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return create_manager(conn, body.model_dump())
    except WorldServiceError as exc:
        return _err(exc)


@router.put("/managers/{managerid}")
def api_update_manager(
    project_id: str,
    managerid: int,
    body: ManagerPayload,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return update_manager(conn, managerid, body.model_dump())
    except WorldServiceError as exc:
        return _err(exc)


@router.get("/formations")
def api_list_formations(
    project_id: str,
    search: str = Query(""),
    limit: int = Query(200, ge=1, le=500),
    conn: sqlite3.Connection = Depends(get_project_db),
) -> list[dict[str, Any]]:
    return list_formations(conn, search=search, limit=limit)


@router.post("/formations")
def api_create_formation(
    project_id: str,
    body: FormationPayload,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return create_formation(conn, body.model_dump())
    except WorldServiceError as exc:
        return _err(exc)


@router.put("/formations/{formationid}")
def api_update_formation(
    project_id: str,
    formationid: int,
    body: FormationPayload,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return update_formation(conn, formationid, body.model_dump())
    except WorldServiceError as exc:
        return _err(exc)
