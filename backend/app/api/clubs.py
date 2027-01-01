"""Rotas FastAPI para ligas, clubes, uniformes (kits) e logos dos times."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from backend.app.api.players import PROJECTS_DIR, SAFE_PROJECT_ID, get_project_db
from backend.app.services.clubs_service import (
    KIT_TYPES,
    ClubServiceError,
    clear_club_logo,
    clear_kit_image,
    create_club,
    create_league,
    delete_club,
    delete_league,
    get_club_detail,
    list_clubs,
    list_leagues,
    list_nations,
    set_club_logo,
    set_kit_image,
    update_club,
    update_league,
    upsert_kit,
)

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_IMAGE_TYPES = {
    b"\x89PNG\r\n\x1a\n": (".png", "image/png"),
    b"\xff\xd8\xff": (".jpg", "image/jpeg"),
}

router = APIRouter(prefix="/api/projects/{project_id}", tags=["leagues", "clubs", "kits"])


def _handle_err(exc: ClubServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": [{"campo": exc.campo, "mensagem": exc.mensagem}]},
    )


def _assets_root(project_id: str) -> Path:
    if not SAFE_PROJECT_ID.match(project_id):
        raise HTTPException(
            status_code=422,
            detail=[{"campo": "project_id", "mensagem": "Identificador de projeto inválido."}],
        )
    return (PROJECTS_DIR / f"{project_id}_assets").resolve()


def _detect_image_ext(data: bytes) -> str | None:
    for magic, (ext, _mime) in ALLOWED_IMAGE_TYPES.items():
        if data.startswith(magic):
            return ext
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def _safe_asset_path(project_id: str, subdir: str, filename: str) -> Path:
    root = _assets_root(project_id)
    target = (root / subdir / Path(filename).name).resolve()
    if not target.is_relative_to(root):
        raise HTTPException(status_code=400, detail=[{"campo": "arquivo", "mensagem": "Caminho inválido."}])
    return target


async def _save_uploaded_image(
    project_id: str, subdir: str, stem: str, upload: UploadFile
) -> tuple[str, Path]:
    data = await upload.read()
    if not data:
        raise ClubServiceError("file", "Arquivo de imagem vazio.")
    if len(data) > MAX_IMAGE_BYTES:
        raise ClubServiceError("file", "Imagem muito grande. Envie um arquivo de até 5 MB.")
    ext = _detect_image_ext(data)
    if ext is None:
        raise ClubServiceError("file", "Formato inválido. Envie uma imagem PNG, JPG ou WEBP.")

    folder = (_assets_root(project_id) / subdir).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    # Remove versões antigas com outra extensão para evitar sobras
    for old_ext in (".png", ".jpg", ".webp"):
        old_file = folder / f"{stem}{old_ext}"
        if old_file.exists():
            old_file.unlink(missing_ok=True)

    filename = f"{stem}{ext}"
    target = folder / filename
    target.write_bytes(data)
    return filename, target


# ---------------------------------------------------------------------------
# Nações & Ligas
# ---------------------------------------------------------------------------


@router.get("/nations")
def api_list_nations(
    project_id: str,
    conn: sqlite3.Connection = Depends(get_project_db),
) -> list[dict[str, Any]]:
    return list_nations(conn)


@router.get("/leagues")
def api_list_leagues(
    project_id: str,
    search: str = Query(""),
    conn: sqlite3.Connection = Depends(get_project_db),
) -> list[dict[str, Any]]:
    return list_leagues(conn, search=search)


@router.post("/leagues", status_code=201)
def api_create_league(
    project_id: str,
    payload: dict[str, Any],
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return create_league(conn, payload)
    except ClubServiceError as exc:
        return _handle_err(exc)


@router.patch("/leagues/{leagueid}")
def api_update_league(
    project_id: str,
    leagueid: int,
    payload: dict[str, Any],
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return update_league(conn, leagueid, payload)
    except ClubServiceError as exc:
        return _handle_err(exc)


@router.delete("/leagues/{leagueid}")
def api_delete_league(
    project_id: str,
    leagueid: int,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return delete_league(conn, leagueid)
    except ClubServiceError as exc:
        return _handle_err(exc)


# ---------------------------------------------------------------------------
# Clubes
# ---------------------------------------------------------------------------


@router.get("/clubs")
def api_list_clubs(
    project_id: str,
    search: str = Query(""),
    league_id: int | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    return list_clubs(
        conn,
        project_id=project_id,
        search=search,
        league_id=league_id,
        page=page,
        page_size=page_size,
    )


@router.post("/clubs", status_code=201)
def api_create_club(
    project_id: str,
    payload: dict[str, Any],
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return create_club(conn, project_id, payload)
    except ClubServiceError as exc:
        return _handle_err(exc)


@router.get("/clubs/{teamid}")
def api_get_club(
    project_id: str,
    teamid: int,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return get_club_detail(conn, project_id, teamid)
    except ClubServiceError as exc:
        return _handle_err(exc)


@router.patch("/clubs/{teamid}")
def api_update_club(
    project_id: str,
    teamid: int,
    payload: dict[str, Any],
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return update_club(conn, project_id, teamid, payload)
    except ClubServiceError as exc:
        return _handle_err(exc)


@router.delete("/clubs/{teamid}")
def api_delete_club(
    project_id: str,
    teamid: int,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        result = delete_club(conn, teamid)
    except ClubServiceError as exc:
        return _handle_err(exc)

    # Limpa arquivos de logo/kits órfãos no disco com segurança
    old_logo = result.pop("old_logo_file", None)
    if old_logo:
        _safe_asset_path(project_id, "logos", old_logo).unlink(missing_ok=True)
    for kf in result.pop("old_kit_files", []):
        if kf:
            _safe_asset_path(project_id, "kits", kf).unlink(missing_ok=True)
    return result


# ---------------------------------------------------------------------------
# Kits (cores/estampa + imagem opcional)
# ---------------------------------------------------------------------------


@router.put("/clubs/{teamid}/kits/{kit_type}")
def api_upsert_kit(
    project_id: str,
    teamid: int,
    kit_type: str,
    payload: dict[str, Any],
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return upsert_kit(conn, project_id, teamid, kit_type, payload)
    except ClubServiceError as exc:
        return _handle_err(exc)


@router.post("/clubs/{teamid}/kits/{kit_type}/image")
async def api_upload_kit_image(
    project_id: str,
    teamid: int,
    kit_type: str,
    file: UploadFile = File(...),
    conn: sqlite3.Connection = Depends(get_project_db),
):
    if kit_type not in KIT_TYPES:
        return _handle_err(ClubServiceError("kit_type", "Tipo de uniforme inválido."))
    try:
        filename, _target = await _save_uploaded_image(
            project_id, "kits", f"kit_{teamid}_{kit_type}", file
        )
        return set_kit_image(conn, project_id, teamid, kit_type, filename)
    except ClubServiceError as exc:
        return _handle_err(exc)


@router.get("/clubs/{teamid}/kits/{kit_type}/image")
def api_get_kit_image(
    project_id: str,
    teamid: int,
    kit_type: str,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    row = conn.execute(
        "SELECT image_path FROM team_kits WHERE teamid = ? AND kit_type = ?",
        (teamid, kit_type),
    ).fetchone()
    if row is None or not row["image_path"]:
        raise HTTPException(status_code=404, detail=[{"campo": "kit", "mensagem": "Imagem não encontrada."}])
    target = _safe_asset_path(project_id, "kits", row["image_path"])
    if not target.is_file():
        raise HTTPException(status_code=404, detail=[{"campo": "kit", "mensagem": "Arquivo ausente."}])
    return FileResponse(str(target), headers={"Cache-Control": "no-store"})


@router.delete("/clubs/{teamid}/kits/{kit_type}/image")
def api_delete_kit_image(
    project_id: str,
    teamid: int,
    kit_type: str,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    old = clear_kit_image(conn, teamid, kit_type)
    if old:
        _safe_asset_path(project_id, "kits", old).unlink(missing_ok=True)
    return {"deleted": True}


# ---------------------------------------------------------------------------
# Logo / Escudo do clube
# ---------------------------------------------------------------------------


@router.post("/clubs/{teamid}/logo")
async def api_upload_club_logo(
    project_id: str,
    teamid: int,
    file: UploadFile = File(...),
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        filename, _target = await _save_uploaded_image(project_id, "logos", f"logo_{teamid}", file)
        return set_club_logo(conn, project_id, teamid, filename)
    except ClubServiceError as exc:
        return _handle_err(exc)


@router.get("/clubs/{teamid}/logo")
def api_get_club_logo(
    project_id: str,
    teamid: int,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    row = conn.execute("SELECT logo_path FROM team_assets WHERE teamid = ?", (teamid,)).fetchone()
    if row is None or not row["logo_path"]:
        raise HTTPException(status_code=404, detail=[{"campo": "logo", "mensagem": "Logo não encontrado."}])
    target = _safe_asset_path(project_id, "logos", row["logo_path"])
    if not target.is_file():
        raise HTTPException(status_code=404, detail=[{"campo": "logo", "mensagem": "Arquivo ausente."}])
    return FileResponse(str(target), headers={"Cache-Control": "no-store"})


@router.delete("/clubs/{teamid}/logo")
def api_delete_club_logo(
    project_id: str,
    teamid: int,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    old = clear_club_logo(conn, teamid)
    if old:
        _safe_asset_path(project_id, "logos", old).unlink(missing_ok=True)
    return {"deleted": True}
