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
    clear_club_extra_asset,
    clear_club_logo,
    clear_kit_image,
    clear_league_logo,
    create_club,
    create_league,
    delete_club,
    delete_league,
    get_club_detail,
    list_clubs,
    list_leagues,
    list_nations,
    set_club_extra_asset,
    set_club_logo,
    set_kit_image,
    set_league_logo,
    swap_league_ids,
    tune_league_overall,
    update_club,
    update_league,
    upsert_kit,
)
from backend.app.services.fifa14_assets import (
    diagnose_project_assets,
    get_club_crest_png,
    get_kit_texture_png,
    get_league_logo_png,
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
    return list_leagues(conn, search=search, project_id=project_id)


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


@router.post("/leagues/swap-ids")
def api_swap_league_ids(
    project_id: str,
    payload: dict[str, Any],
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        a = int(payload.get("league_id_a", 0))
        b = int(payload.get("league_id_b", 0))
        return swap_league_ids(conn, a, b)
    except (TypeError, ValueError):
        return _handle_err(ClubServiceError("leagueid", "IDs de liga inválidos."))
    except ClubServiceError as exc:
        return _handle_err(exc)


@router.post("/leagues/{leagueid}/tune-overall")
def api_tune_league_overall(
    project_id: str,
    leagueid: int,
    payload: dict[str, Any],
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        delta = int(payload.get("delta", 0))
        return tune_league_overall(conn, leagueid, delta)
    except (TypeError, ValueError):
        return _handle_err(ClubServiceError("delta", "Valor inválido."))
    except ClubServiceError as exc:
        return _handle_err(exc)


@router.post("/leagues/{leagueid}/logo/{slot}")
async def api_upload_league_logo(
    project_id: str,
    leagueid: int,
    slot: str,
    file: UploadFile = File(...),
    conn: sqlite3.Connection = Depends(get_project_db),
):
    if slot not in ("main", "banner"):
        return _handle_err(ClubServiceError("slot", "Slot inválido (use main ou banner)."))
    try:
        filename, _target = await _save_uploaded_image(
            project_id, "leagues", f"league_{leagueid}_{slot}", file
        )
        return set_league_logo(conn, project_id, leagueid, slot, filename)
    except ClubServiceError as exc:
        return _handle_err(exc)


@router.get("/leagues/{leagueid}/logo/{slot}")
def api_get_league_logo(
    project_id: str,
    leagueid: int,
    slot: str,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    if slot not in ("main", "banner"):
        raise HTTPException(status_code=404, detail=[{"campo": "slot", "mensagem": "Slot inválido."}])
    row = conn.execute("SELECT raw_json FROM leagues WHERE leagueid = ?", (leagueid,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=[{"campo": "leagueid", "mensagem": "Liga não encontrada."}])
    import json as _json

    try:
        raw_obj = _json.loads(row["raw_json"] or "{}")
    except _json.JSONDecodeError:
        raw_obj = {}
    key = "logo_256_file" if slot == "main" else "logo_banner_file"
    fname = raw_obj.get(key)
    if fname:
        target = _safe_asset_path(project_id, "leagues", str(fname))
        if target.is_file():
            return FileResponse(str(target), headers={"Cache-Control": "no-store"})

    game_png = get_league_logo_png(conn, project_id, leagueid, slot)
    if game_png is not None and game_png.is_file():
        return FileResponse(
            str(game_png),
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=3600"},
        )
    raise HTTPException(status_code=404, detail=[{"campo": "logo", "mensagem": "Logo não encontrado."}])


@router.delete("/leagues/{leagueid}/logo/{slot}")
def api_delete_league_logo(
    project_id: str,
    leagueid: int,
    slot: str,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    if slot not in ("main", "banner"):
        return _handle_err(ClubServiceError("slot", "Slot inválido."))
    old = clear_league_logo(conn, leagueid, slot)
    if old:
        _safe_asset_path(project_id, "leagues", str(old)).unlink(missing_ok=True)
    return {"deleted": True}


@router.patch("/leagues/{leagueid}")
def api_update_league(
    project_id: str,
    leagueid: int,
    payload: dict[str, Any],
    conn: sqlite3.Connection = Depends(get_project_db),
):
    try:
        return update_league(conn, leagueid, payload, project_id=project_id)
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
    frame: int = Query(0, ge=0, le=32),
    source: str = Query("auto"),
    conn: sqlite3.Connection = Depends(get_project_db),
):
    if kit_type not in KIT_TYPES:
        raise HTTPException(status_code=404, detail=[{"campo": "kit_type", "mensagem": "Tipo inválido."}])
    if source != "game":
        row = conn.execute(
            "SELECT image_path FROM team_kits WHERE teamid = ? AND kit_type = ?",
            (teamid, kit_type),
        ).fetchone()
        if row is not None and row["image_path"]:
            target = _safe_asset_path(project_id, "kits", row["image_path"])
            if target.is_file():
                return FileResponse(str(target), headers={"Cache-Control": "no-store"})

    if source != "custom":
        trow = conn.execute("SELECT assetid FROM teams WHERE teamid = ?", (teamid,)).fetchone()
        if trow is not None:
            asset_id = int(trow["assetid"]) if trow["assetid"] is not None else teamid
            res = get_kit_texture_png(
                conn,
                project_id,
                teamid,
                kit_type,
                frame=frame,
                assetid=asset_id,
            )
            if res is not None and res[0].is_file():
                return FileResponse(
                    str(res[0]),
                    media_type="image/png",
                    headers={"Cache-Control": "public, max-age=3600"},
                )

    raise HTTPException(status_code=404, detail=[{"campo": "kit", "mensagem": "Imagem não encontrada."}])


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
    if row is not None and row["logo_path"]:
        target = _safe_asset_path(project_id, "logos", row["logo_path"])
        if target.is_file():
            return FileResponse(str(target), headers={"Cache-Control": "no-store"})

    trow = conn.execute("SELECT assetid FROM teams WHERE teamid = ?", (teamid,)).fetchone()
    if trow is None:
        raise HTTPException(status_code=404, detail=[{"campo": "teamid", "mensagem": "Clube não encontrado."}])
    asset_id = int(trow["assetid"]) if trow["assetid"] is not None else teamid
    game_png = get_club_crest_png(conn, project_id, teamid, asset_id)
    if game_png is not None and game_png.is_file():
        return FileResponse(
            str(game_png),
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=3600"},
        )
    raise HTTPException(status_code=404, detail=[{"campo": "logo", "mensagem": "Logo não encontrado."}])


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


@router.post("/clubs/{teamid}/asset/{slot}")
async def api_upload_club_extra_asset(
    project_id: str,
    teamid: int,
    slot: str,
    file: UploadFile = File(...),
    conn: sqlite3.Connection = Depends(get_project_db),
):
    if slot not in ("adboard", "flag"):
        return _handle_err(ClubServiceError("slot", "Slot inválido (use adboard ou flag)."))
    try:
        filename, _target = await _save_uploaded_image(project_id, "clubs", f"{slot}_{teamid}", file)
        return set_club_extra_asset(conn, project_id, teamid, slot, filename)
    except ClubServiceError as exc:
        return _handle_err(exc)


@router.get("/clubs/{teamid}/asset/{slot}")
def api_get_club_extra_asset(
    project_id: str,
    teamid: int,
    slot: str,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    if slot not in ("adboard", "flag"):
        raise HTTPException(status_code=404, detail=[{"campo": "slot", "mensagem": "Slot inválido."}])
    row = conn.execute("SELECT raw_json FROM teams WHERE teamid = ?", (teamid,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=[{"campo": "teamid", "mensagem": "Clube não encontrado."}])
    import json as _json

    try:
        raw_obj = _json.loads(row["raw_json"] or "{}")
    except _json.JSONDecodeError:
        raw_obj = {}
    key = "adboard_file" if slot == "adboard" else "flag_file"
    fname = raw_obj.get(key)
    if not fname:
        raise HTTPException(status_code=404, detail=[{"campo": "asset", "mensagem": "Imagem não encontrada."}])
    target = _safe_asset_path(project_id, "clubs", str(fname))
    if not target.is_file():
        raise HTTPException(status_code=404, detail=[{"campo": "asset", "mensagem": "Arquivo ausente."}])
    return FileResponse(str(target), headers={"Cache-Control": "no-store"})


@router.delete("/clubs/{teamid}/asset/{slot}")
def api_delete_club_extra_asset(
    project_id: str,
    teamid: int,
    slot: str,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    if slot not in ("adboard", "flag"):
        return _handle_err(ClubServiceError("slot", "Slot inválido."))
    old = clear_club_extra_asset(conn, teamid, slot)
    if old:
        _safe_asset_path(project_id, "clubs", str(old)).unlink(missing_ok=True)
    return {"deleted": True}


@router.get("/assets/diagnostics")
def api_diagnose_assets(
    project_id: str,
    teamid: int | None = Query(241),
    playerid: int | None = Query(158023),
    leagueid: int | None = Query(None),
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    return diagnose_project_assets(conn, teamid=teamid, playerid=playerid, leagueid=leagueid)
