"""Rotas FastAPI para gerenciamento de projetos, jogadores e validação."""

from __future__ import annotations

from contextlib import closing
import gc
import json
import os
import re
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Any, Generator

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from backend.app.db.init_db import get_connection, init_project_db
from backend.app.services.fifa14_assets import (
    get_player_miniface_png,
    has_club_crest,
    has_player_miniface,
    invalidate_player_miniface_cache,
)
from backend.app.services.history_service import record_undo
from backend.app.services.miniface_batch_service import (
    MAX_BATCH_FILES,
    MAX_IMAGE_BYTES,
    MAX_TOTAL_UNCOMPRESSED_BYTES,
    MAX_ZIP_BYTES,
    MinifaceBatchError,
    extract_entries_from_zip,
    process_miniface_batch,
    safe_basename,
)
from backend.app.services.t3db_bridge import T3DBError, read_table
from backend.app.services.validator import (
    ATTRIBUTE_COLUMNS,
    EDITABLE_PLAYER_COLUMNS,
    validate_player_patch,
    validate_project,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
_DATA_DIR = os.environ.get("FIFA14_STUDIO_DATA_DIR")
PROJECTS_DIR = (Path(_DATA_DIR) / "projects") if _DATA_DIR else (PROJECT_ROOT / "projects")
SAFE_PROJECT_ID = re.compile(r"^[a-zA-Z0-9_-]+$")

router = APIRouter(prefix="/api", tags=["projects", "players"])


class CreateProjectRequest(BaseModel):
    nome: str = Field(..., min_length=1, max_length=100)
    fifa_path: str = Field(..., min_length=1)
    meta_path: str = Field(..., min_length=1)


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or "projeto"


def _resolve_project_db(project_id: str) -> Path:
    if not SAFE_PROJECT_ID.match(project_id):
        raise HTTPException(
            status_code=422,
            detail=[{"campo": "project_id", "mensagem": "Identificador de projeto inválido."}],
        )
    db_path = PROJECTS_DIR / f"{project_id}.sqlite"
    if not db_path.exists():
        raise HTTPException(
            status_code=404,
            detail=[{"campo": "project_id", "mensagem": f"Projeto '{project_id}' não encontrado."}],
        )
    return db_path


def get_project_db(project_id: str) -> Generator[sqlite3.Connection, None, None]:
    """Dependency injection: abre uma conexão SQLite isolada e thread-safe por request."""
    db_path = _resolve_project_db(project_id)
    conn = sqlite3.connect(db_path, check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 30000;")
    try:
        yield conn
    finally:
        conn.close()


def _to_int(val: Any, default: int) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _split_raw(row: dict[str, Any], known_cols: set[str]) -> str:
    extra = {k: v for k, v in row.items() if k not in known_cols}
    return json.dumps(extra, ensure_ascii=False)


def _enrich_player_detail(conn: sqlite3.Connection, project_id: str, row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    raw_str = data.get("raw_json", "{}")
    try:
        raw_obj = json.loads(raw_str) if isinstance(raw_str, str) else (raw_str or {})
    except json.JSONDecodeError:
        raw_obj = {}
    data["raw_json"] = raw_obj

    name_ids = [
        int(data.get("firstnameid") or 0),
        int(data.get("lastnameid") or 0),
        int(data.get("commonnameid") or 0),
        int(data.get("playerjerseynameid") or 0),
    ]
    non_zero = [n for n in set(name_ids) if n > 0]
    name_map: dict[int, str] = {}
    if non_zero:
        q = f"SELECT nameid, name FROM playernames WHERE nameid IN ({','.join(['?'] * len(non_zero))})"
        for nr in conn.execute(q, non_zero).fetchall():
            name_map[int(nr["nameid"])] = str(nr["name"] or "")

    data["firstname"] = name_map.get(name_ids[0], "")
    data["lastname"] = name_map.get(name_ids[1], "")
    data["commonname"] = name_map.get(name_ids[2], "")
    data["playerjerseyname"] = name_map.get(name_ids[3], "")

    nat_row = conn.execute(
        "SELECT nationname FROM nations WHERE nationid = ?", (data.get("nationality"),)
    ).fetchone()
    data["nation_name"] = str(nat_row["nationname"]) if nat_row else ""

    team_row = conn.execute(
        """
        SELECT tpl.teamid, tpl.jerseynumber, tpl.position, tpl.is_captain, t.teamname, t.assetid
        FROM teamplayerlinks tpl
        JOIN teams t ON t.teamid = tpl.teamid
        WHERE tpl.playerid = ?
        ORDER BY tpl.artificialkey ASC
        LIMIT 1
        """,
        (data["playerid"],),
    ).fetchone()
    if team_row is not None:
        tid = int(team_row["teamid"])
        asset_id = int(team_row["assetid"]) if team_row["assetid"] is not None else tid
        has_logo = False
        has_custom_logo = False
        logo_url: str | None = None
        try:
            lr = conn.execute("SELECT logo_path, updated_at FROM team_assets WHERE teamid = ?", (tid,)).fetchone()
            if lr and lr["logo_path"]:
                has_logo = True
                has_custom_logo = True
                logo_url = f"/api/projects/{project_id}/clubs/{tid}/logo?v={lr['updated_at']}"
        except sqlite3.OperationalError:
            pass
        if not has_logo and has_club_crest(conn, tid, asset_id, project_id=project_id):
            has_logo = True
            logo_url = f"/api/projects/{project_id}/clubs/{tid}/logo?v=game"
        data["team"] = {
            "teamid": tid,
            "teamname": str(team_row["teamname"]),
            "jerseynumber": int(team_row["jerseynumber"]),
            "position": int(team_row["position"]),
            "is_captain": bool(team_row["is_captain"]),
            "has_logo": has_logo,
            "has_custom_logo": has_custom_logo,
            "logo_url": logo_url,
        }
    else:
        data["team"] = None

    face_file = raw_obj.get("face_file")
    face_v = str(raw_obj.get("face_updated_at") or "1")
    has_custom_face = bool(face_file)
    has_game_face = (
        False
        if has_custom_face
        else has_player_miniface(
            conn,
            int(data["playerid"]),
            int(data.get("headassetid") or 0),
            project_id=project_id,
        )
    )
    data["has_face"] = bool(has_custom_face or has_game_face)
    data["has_custom_face"] = has_custom_face
    if has_custom_face:
        data["face_url"] = f"/api/projects/{project_id}/players/{data['playerid']}/face?v={face_v}"
    elif has_game_face:
        head_id = int(data.get("headassetid") or 0)
        data["face_url"] = f"/api/projects/{project_id}/players/{data['playerid']}/face?v=game-{head_id}"
    else:
        data["face_url"] = None
    return data


def _format_player_detail(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    raw_str = data.get("raw_json", "{}")
    try:
        data["raw_json"] = json.loads(raw_str) if isinstance(raw_str, str) else raw_str
    except json.JSONDecodeError:
        data["raw_json"] = {}
    return data


def _upsert_player_name(conn: sqlite3.Connection, current_id: int, new_text: str) -> int:
    clean = new_text.strip()
    if not clean:
        return 0
    existing = conn.execute(
        "SELECT nameid FROM playernames WHERE name = ? LIMIT 1", (clean,)
    ).fetchone()
    if existing is not None:
        return int(existing["nameid"])
    row = conn.execute("SELECT next_custom_nameid FROM project_meta WHERE id = 1").fetchone()
    nid = max(50000, int(row["next_custom_nameid"]) if row else 50000)
    while conn.execute("SELECT 1 FROM playernames WHERE nameid = ?", (nid,)).fetchone():
        nid += 1
    conn.execute(
        "INSERT INTO playernames (nameid, name, commentaryid, source_table) VALUES (?, ?, 900000, 'editedplayernames')",
        (nid, clean),
    )
    conn.execute("UPDATE project_meta SET next_custom_nameid = ? WHERE id = 1", (nid + 1,))
    return nid


def _import_from_t3db(conn: sqlite3.Connection, db_path: Path, meta_path: Path) -> int:
    """Importa tabelas do fifa_ng_db.db para o SQLite do projeto preservando campos extras."""
    # 1. Nações (opcional caso não exista em bancos reduzidos)
    try:
        nations = read_table(db_path, meta_path, "nations").get("rows", [])
    except T3DBError:
        nations = []

    known_nation_cols = {"nationid", "nationname", "isocountrycode", "confederationid", "top_tier"}
    for n in nations:
        nid = _to_int(n.get("nationid"), -1)
        if nid < 0:
            continue
        conn.execute(
            """
            INSERT OR REPLACE INTO nations
                (nationid, nationname, isocountrycode, confederationid, top_tier, raw_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                nid,
                str(n.get("nationname") or f"Nação {nid}"),
                n.get("isocountrycode"),
                _to_int(n.get("confederationid"), 0),
                _to_int(n.get("top_tier"), 0),
                _split_raw(n, known_nation_cols),
            ),
        )

    # 2. Ligas (opcional — importado da tabela `leagues` do FIFA 14 quando presente)
    from backend.app.services.clubs_service import ensure_club_tables

    ensure_club_tables(conn)
    try:
        league_rows = read_table(db_path, meta_path, "leagues").get("rows", [])
    except T3DBError:
        league_rows = []
    known_league_cols = {"leagueid", "leaguename", "leagueabbr", "countryid", "nationid", "level"}
    for lg in league_rows:
        lid = _to_int(lg.get("leagueid"), -1)
        if lid <= 0:
            continue
        cid = _to_int(lg.get("countryid") or lg.get("nationid"), 0)
        nation_exists = (
            cid > 0
            and conn.execute("SELECT 1 FROM nations WHERE nationid = ?", (cid,)).fetchone() is not None
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO leagues
                (leagueid, leaguename, leagueabbr, nationid, level, raw_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                lid,
                str(lg.get("leaguename") or f"Liga {lid}"),
                lg.get("leagueabbr"),
                cid if nation_exists else None,
                max(1, min(10, _to_int(lg.get("level"), 1))),
                _split_raw(lg, known_league_cols),
            ),
        )

    # 3. Times
    try:
        teams = read_table(db_path, meta_path, "teams").get("rows", [])
    except T3DBError:
        teams = []

    known_team_cols = {
        "teamid",
        "teamname",
        "teamnameabbr",
        "leagueid",
        "nationid",
        "assetid",
        "homestadium",
        "transferbudget",
        "domesticprestige",
        "internationalprestige",
    }
    for t in teams:
        tid = _to_int(t.get("teamid"), -1)
        if tid < 0:
            continue
        nat_id = _to_int(t.get("nationid"), 0)
        if nat_id > 0:
            conn.execute(
                "INSERT OR IGNORE INTO nations (nationid, nationname) VALUES (?, ?)",
                (nat_id, f"Nação {nat_id}"),
            )
        dom = max(1, min(20, _to_int(t.get("domesticprestige"), 1)))
        intl = max(1, min(20, _to_int(t.get("internationalprestige"), 1)))
        raw_lid = _to_int(t.get("leagueid"), 0)
        conn.execute(
            """
            INSERT OR REPLACE INTO teams (
                teamid, teamname, teamnameabbr, leagueid, nationid, assetid,
                homestadium, transferbudget, domesticprestige, internationalprestige, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tid,
                str(t.get("teamname") or f"Time {tid}"),
                t.get("teamnameabbr"),
                raw_lid if raw_lid > 0 else None,
                nat_id if nat_id > 0 else None,
                t.get("assetid"),
                t.get("homestadium"),
                _to_int(t.get("transferbudget"), 0),
                dom,
                intl,
                _split_raw(t, known_team_cols),
            ),
        )

    # 3b. Vínculos Liga <-> Time (no FIFA 14 real, `teams` não guarda `leagueid`)
    try:
        league_links = read_table(db_path, meta_path, "leagueteamlinks").get("rows", [])
    except T3DBError:
        league_links = []
    for ltl in league_links:
        tid = _to_int(ltl.get("teamid"), -1)
        lid = _to_int(ltl.get("leagueid"), -1)
        if tid <= 0 or lid <= 0:
            continue
        conn.execute(
            """
            INSERT OR IGNORE INTO leagues (leagueid, leaguename, leagueabbr, nationid, level)
            VALUES (?, ?, ?, NULL, 1)
            """,
            (lid, f"Liga {lid}", f"L{lid}"),
        )
        conn.execute(
            "UPDATE teams SET leagueid = ? WHERE teamid = ? AND (leagueid IS NULL OR leagueid = 0)",
            (lid, tid),
        )

    # 3. Dicionários de nomes (playernames, dcplayernames, editedplayernames)
    for source_table in ("playernames", "dcplayernames", "editedplayernames"):
        try:
            name_rows = read_table(db_path, meta_path, source_table).get("rows", [])
        except T3DBError:
            continue
        for nr in name_rows:
            nameid = _to_int(nr.get("nameid"), -1)
            if nameid <= 0:
                continue
            conn.execute(
                """
                INSERT OR REPLACE INTO playernames (nameid, name, commentaryid, source_table)
                VALUES (?, ?, ?, ?)
                """,
                (
                    nameid,
                    str(nr.get("name") or ""),
                    _to_int(nr.get("commentaryid"), 900000),
                    source_table,
                ),
            )

    # 4. Jogadores
    players = read_table(db_path, meta_path, "players").get("rows", [])
    typed_cols = [
        "playerid",
        "firstnameid",
        "lastnameid",
        "commonnameid",
        "playerjerseynameid",
        "nationality",
        "birthdate",
        "height",
        "weight",
        "preferredfoot",
        "weakfootabilitytypecode",
        "skillmoves",
        "preferredposition1",
        "preferredposition2",
        "preferredposition3",
        "preferredposition4",
        "overallrating",
        "potential",
        "internationalrep",
        *ATTRIBUTE_COLUMNS,
        "headassetid",
        "headclasscode",
        "hairtypecode",
        "contractvaliduntil",
    ]
    known_player_cols = set(typed_cols)
    placeholders = ", ".join(["?"] * (len(typed_cols) + 3))
    col_sql = ", ".join([*typed_cols, "is_custom", "is_modified", "raw_json"])

    imported_players = 0
    for p in players:
        pid = _to_int(p.get("playerid"), -1)
        if pid < 0:
            continue

        nat = _to_int(p.get("nationality"), 1)
        conn.execute(
            "INSERT OR IGNORE INTO nations (nationid, nationname) VALUES (?, ?)",
            (nat, f"Nação {nat}"),
        )
        for name_col in ("firstnameid", "lastnameid", "commonnameid", "playerjerseynameid"):
            nid = _to_int(p.get(name_col), 0)
            if nid > 0:
                conn.execute(
                    "INSERT OR IGNORE INTO playernames (nameid, name, source_table) VALUES (?, '', 'playernames')",
                    (nid,),
                )

        values: list[Any] = [
            pid,
            _to_int(p.get("firstnameid"), 0),
            _to_int(p.get("lastnameid"), 0),
            _to_int(p.get("commonnameid"), 0),
            _to_int(p.get("playerjerseynameid"), 0),
            nat,
            _to_int(p.get("birthdate"), 149000),
            max(150, min(215, _to_int(p.get("height"), 180))),
            max(45, min(120, _to_int(p.get("weight"), 75))),
            1 if _to_int(p.get("preferredfoot"), 1) != 2 else 2,
            max(1, min(5, _to_int(p.get("weakfootabilitytypecode"), 3))),
            max(0, min(4, _to_int(p.get("skillmoves"), 2))),
            max(0, min(27, _to_int(p.get("preferredposition1"), 0))),
            max(-1, min(27, _to_int(p.get("preferredposition2"), -1))),
            max(-1, min(27, _to_int(p.get("preferredposition3"), -1))),
            max(-1, min(27, _to_int(p.get("preferredposition4"), -1))),
            max(1, min(99, _to_int(p.get("overallrating"), 60))),
            max(1, min(99, _to_int(p.get("potential"), 70))),
            max(1, min(5, _to_int(p.get("internationalrep"), 1))),
        ]
        for attr in ATTRIBUTE_COLUMNS:
            default_attr = 10 if attr.startswith("gk") else 60
            values.append(max(1, min(99, _to_int(p.get(attr), default_attr))))
        values.extend(
            [
                _to_int(p.get("headassetid"), 0),
                _to_int(p.get("headclasscode"), 0),
                _to_int(p.get("hairtypecode"), 0),
                _to_int(p.get("contractvaliduntil"), 2016),
                0,  # is_custom
                0,  # is_modified
                _split_raw(p, known_player_cols),
            ]
        )
        conn.execute(f"INSERT OR REPLACE INTO players ({col_sql}) VALUES ({placeholders})", values)
        imported_players += 1

    # 5. Vínculos Time <-> Jogador
    try:
        links = read_table(db_path, meta_path, "teamplayerlinks").get("rows", [])
    except T3DBError:
        links = []

    known_link_cols = {"artificialkey", "teamid", "playerid", "jerseynumber", "position", "is_captain"}
    for lk in links:
        tid = _to_int(lk.get("teamid"), -1)
        pid = _to_int(lk.get("playerid"), -1)
        if tid < 0 or pid < 0:
            continue
        team_ok = conn.execute("SELECT 1 FROM teams WHERE teamid = ?", (tid,)).fetchone()
        player_ok = conn.execute("SELECT 1 FROM players WHERE playerid = ?", (pid,)).fetchone()
        if not team_ok or not player_ok:
            continue
        conn.execute(
            """
            INSERT OR IGNORE INTO teamplayerlinks
                (teamid, playerid, jerseynumber, position, is_captain, raw_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                tid,
                pid,
                max(1, min(99, _to_int(lk.get("jerseynumber"), 1))),
                _to_int(lk.get("position"), 28),
                1 if _to_int(lk.get("is_captain"), 0) == 1 else 0,
                _split_raw(lk, known_link_cols),
            ),
        )

    # 6. Uniformes (teamkits) — importa cores e golas reais do FIFA 14
    from backend.app.services.clubs_service import import_teamkits_rows

    try:
        kit_rows = read_table(db_path, meta_path, "teamkits").get("rows", [])
    except T3DBError:
        kit_rows = []
    if kit_rows:
        import_teamkits_rows(conn, kit_rows)

    return imported_players


@router.get("/projects")
def list_projects() -> list[dict[str, Any]]:
    """Lista todos os projetos SQLite disponíveis na pasta `projects/`."""
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    result: list[dict[str, Any]] = []
    for db_file in sorted(PROJECTS_DIR.glob("*.sqlite")):
        meta = None
        try:
            with closing(get_connection(db_file)) as conn:
                meta = conn.execute(
                    "SELECT project_name, fifa_install_path, source_db_path, created_at FROM project_meta WHERE id = 1"
                ).fetchone()
        except sqlite3.Error:
            meta = None

        result.append(
            {
                "id": db_file.stem,
                "nome": meta["project_name"] if meta else db_file.stem,
                "caminho": str(db_file.resolve()),
                "criado_em": meta["created_at"] if meta else None,
                "fifa_path": meta["fifa_install_path"] if meta else None,
                "source_db_path": meta["source_db_path"] if meta else None,
            }
        )
    return result


class OpenFifa14Request(BaseModel):
    install_dir: str | None = None
    fifa_path: str | None = None
    meta_path: str | None = None
    lan_db_path: str | None = None
    project_name: str | None = None
    force_reimport: bool = False


def _norm_path_key(p: Path) -> str:
    return os.path.normcase(str(p.resolve()))


def _delete_project_files(db_path: Path, assets_dir: Path | None = None) -> None:
    """Fecha WAL/referências SQLite pendentes e remove o projeto sem falhar por lock no Windows."""
    gc.collect()
    wal_path = Path(f"{db_path}-wal")
    shm_path = Path(f"{db_path}-shm")
    if (
        db_path.exists()
        and wal_path.exists()
        and wal_path.stat().st_size > 0
        and (not shm_path.exists() or shm_path.stat().st_size >= 32)
    ):
        try:
            with closing(sqlite3.connect(db_path, timeout=5.0)) as conn:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        except sqlite3.Error:
            pass
    gc.collect()

    last_err: OSError | None = None
    for suffix in ("", "-wal", "-shm"):
        target = Path(f"{db_path}{suffix}")
        for attempt in range(8):
            if not target.exists():
                break
            try:
                target.unlink(missing_ok=True)
                last_err = None
                break
            except OSError as exc:
                last_err = exc
                gc.collect()
                if attempt < 7:
                    time.sleep(0.05)
        if last_err is not None and target.exists():
            raise HTTPException(
                status_code=409,
                detail=[
                    {
                        "campo": "project_id",
                        "mensagem": (
                            f"Não foi possível apagar '{target.name}' porque o arquivo ainda está em uso "
                            f"({last_err}). Feche outros programas usando a pasta e tente novamente."
                        ),
                    }
                ],
            )

    if assets_dir is not None and assets_dir.is_dir():
        for attempt in range(5):
            try:
                shutil.rmtree(assets_dir)
                break
            except OSError:
                gc.collect()
                if attempt < 4:
                    time.sleep(0.05)
                else:
                    shutil.rmtree(assets_dir, ignore_errors=True)


def _find_project_by_source_db(db_path: Path) -> tuple[str, str] | None:
    """Procura projeto existente cujo `source_db_path` corresponda ao `fifa_ng_db.db` informado."""
    target_key = _norm_path_key(db_path)
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    for sqlite_file in sorted(PROJECTS_DIR.glob("*.sqlite")):
        try:
            with closing(get_connection(sqlite_file)) as conn:
                row = conn.execute(
                    "SELECT project_name, source_db_path FROM project_meta WHERE id = 1"
                ).fetchone()
                if row and row["source_db_path"]:
                    if _norm_path_key(Path(str(row["source_db_path"]))) == target_key:
                        return sqlite_file.stem, str(row["project_name"] or sqlite_file.stem)
        except (sqlite3.Error, OSError):
            continue
    return None


@router.post("/projects")
def create_project(body: CreateProjectRequest) -> dict[str, Any]:
    """Cria novo projeto isolado e importa os dados iniciais do `fifa_ng_db.db`."""
    db_path = Path(body.fifa_path).expanduser()
    meta_path = Path(body.meta_path).expanduser()

    if not db_path.exists():
        raise HTTPException(
            status_code=422,
            detail=[{"campo": "fifa_path", "mensagem": f"Arquivo não encontrado: {db_path}"}],
        )
    if not meta_path.exists():
        raise HTTPException(
            status_code=422,
            detail=[{"campo": "meta_path", "mensagem": f"Arquivo XML não encontrado: {meta_path}"}],
        )

    base_id = _slugify(body.nome)
    project_id = base_id
    counter = 2
    while (PROJECTS_DIR / f"{project_id}.sqlite").exists():
        project_id = f"{base_id}-{counter}"
        counter += 1

    project_db_path = PROJECTS_DIR / f"{project_id}.sqlite"
    init_project_db(
        project_db_path=project_db_path,
        project_name=body.nome.strip(),
        fifa_install_path=db_path.parent,
        source_db_path=db_path,
        source_meta_xml=meta_path,
    )

    try:
        with closing(get_connection(project_db_path)) as conn:
            total_jogadores = _import_from_t3db(conn, db_path, meta_path)
            conn.execute(
                """
                INSERT INTO audit_log (action, entity_type, message, details_json)
                VALUES ('importacao_inicial', 'project', ?, ?)
                """,
                (
                    f"Projeto '{body.nome.strip()}' importado com {total_jogadores} jogador(es).",
                    json.dumps({"total_jogadores": total_jogadores}, ensure_ascii=False),
                ),
            )
            conn.commit()
    except T3DBError as exc:
        _delete_project_files(project_db_path)
        raise HTTPException(
            status_code=500,
            detail=[{"campo": "fifa_path", "mensagem": f"Erro ao ler fifa_ng_db.db: {exc}"}],
        ) from exc

    return {
        "id": project_id,
        "nome": body.nome.strip(),
        "total_jogadores": total_jogadores,
    }


@router.post("/projects/open-fifa14")
def open_fifa14(body: OpenFifa14Request) -> dict[str, Any]:
    """Abre o próprio FIFA 14 instalado (estilo Creation Master 14: Open - FIFA 14 / lan.db / Select all)."""
    from backend.app.api.system import (
        _check_fifa_root,
        detect_fifa14_installations,
        find_sibling_fifa_db,
    )

    db_path: Path | None = Path(body.fifa_path).expanduser() if (body.fifa_path and body.fifa_path.strip()) else None
    meta_path: Path | None = Path(body.meta_path).expanduser() if (body.meta_path and body.meta_path.strip()) else None
    lan_path: Path | None = Path(body.lan_db_path).expanduser() if (body.lan_db_path and body.lan_db_path.strip()) else None
    install_dir_raw = body.install_dir.strip() if body.install_dir else ""

    if install_dir_raw and db_path is None:
        hit = _check_fifa_root(Path(install_dir_raw).expanduser())
        if not hit:
            return {
                "status": "not_found",
                "is_windows": os.name == "nt",
                "installs": [],
                "mensagem": f"fifa_ng_db.db não encontrado em '{install_dir_raw}'. Selecione a pasta do FIFA 14 ou Game\\data\\db.",
            }
        db_path = Path(hit["fifa_path"])
        if meta_path is None and hit["meta_path"]:
            meta_path = Path(hit["meta_path"])

    if lan_path is not None:
        if not lan_path.is_file():
            raise HTTPException(
                status_code=422,
                detail=[{"campo": "lan_db_path", "mensagem": f"Arquivo lan.db não encontrado: {lan_path}"}],
            )
        if db_path is None:
            found_db, found_meta = find_sibling_fifa_db(lan_path)
            if found_db is not None:
                db_path = found_db
                if meta_path is None and found_meta is not None:
                    meta_path = found_meta
            else:
                db_path = lan_path
                if meta_path is None:
                    for cand_meta in (
                        lan_path.parent / f"{lan_path.stem}-meta.xml",
                        lan_path.parent / "fifa_ng_db-meta.xml",
                    ):
                        if cand_meta.is_file():
                            meta_path = cand_meta
                            break

    if db_path is None:
        detected = detect_fifa14_installations()
        installs = detected.get("installs", [])
        if not installs:
            return {
                "status": "not_found",
                "is_windows": bool(detected.get("is_windows")),
                "installs": [],
                "mensagem": (
                    "Nenhuma instalação do FIFA 14 encontrada automaticamente. "
                    "Selecione a pasta do FIFA 14 ou informe os arquivos manualmente."
                ),
            }
        if len(installs) > 1:
            return {
                "status": "multiple",
                "is_windows": bool(detected.get("is_windows")),
                "installs": installs,
                "mensagem": f"{len(installs)} instalações do FIFA 14 detectadas. Escolha qual deseja abrir.",
            }
        chosen = installs[0]
        db_path = Path(chosen["fifa_path"])
        if meta_path is None and chosen.get("meta_path"):
            meta_path = Path(chosen["meta_path"])

    if not db_path.is_file():
        raise HTTPException(
            status_code=422,
            detail=[{"campo": "fifa_path", "mensagem": f"Banco fifa_ng_db.db não encontrado: {db_path}"}],
        )

    if meta_path is None:
        for cand_meta in (
            db_path.parent / "fifa_ng_db-meta.xml",
            db_path.parent / f"{db_path.stem}-meta.xml",
        ):
            if cand_meta.is_file():
                meta_path = cand_meta
                break

    if meta_path is None or not meta_path.is_file():
        return {
            "status": "missing_meta",
            "is_windows": os.name == "nt",
            "fifa_path": str(db_path),
            "mensagem": (
                f"fifa_ng_db.db encontrado em '{db_path.parent}', mas fifa_ng_db-meta.xml não foi localizado. "
                "Use 'Abrir - Selecionar tudo' para indicar o XML."
            ),
        }

    existing = _find_project_by_source_db(db_path)
    if existing is not None and not body.force_reimport:
        existing_id, existing_name = existing
        project_db_path = PROJECTS_DIR / f"{existing_id}.sqlite"
        with closing(get_connection(project_db_path)) as conn:
            total_jogadores = int(conn.execute("SELECT COUNT(*) FROM players").fetchone()[0])
            if lan_path is not None:
                conn.execute(
                    """
                    INSERT INTO audit_log (action, entity_type, message, details_json)
                    VALUES ('open_lan_db', 'project', ?, ?)
                    """,
                    (
                        f"FIFA 14 aberto com idioma selecionado: {lan_path.name}.",
                        json.dumps({"lan_db_path": str(lan_path)}, ensure_ascii=False),
                    ),
                )
                conn.commit()
        return {
            "status": "opened",
            "reused": True,
            "id": existing_id,
            "nome": existing_name,
            "total_jogadores": total_jogadores,
            "fifa_path": str(db_path.resolve()),
            "meta_path": str(meta_path.resolve()),
            "lan_db_path": str(lan_path.resolve()) if lan_path else None,
        }

    if existing is not None and body.force_reimport:
        project_id, project_name = existing
        project_db_path = PROJECTS_DIR / f"{project_id}.sqlite"
        _delete_project_files(project_db_path, PROJECTS_DIR / f"{project_id}_assets")
    else:
        default_name = (body.project_name or "").strip()
        if not default_name:
            default_name = f"FIFA 14 ({lan_path.stem})" if lan_path else "FIFA 14"
        project_name = default_name
        base_id = _slugify(project_name)
        project_id = base_id
        counter = 2
        while (PROJECTS_DIR / f"{project_id}.sqlite").exists():
            project_id = f"{base_id}-{counter}"
            counter += 1
        project_db_path = PROJECTS_DIR / f"{project_id}.sqlite"

    init_project_db(
        project_db_path=project_db_path,
        project_name=project_name,
        fifa_install_path=db_path.parent,
        source_db_path=db_path,
        source_meta_xml=meta_path,
    )

    try:
        with closing(get_connection(project_db_path)) as conn:
            total_jogadores = _import_from_t3db(conn, db_path, meta_path)
            conn.execute(
                """
                INSERT INTO audit_log (action, entity_type, message, details_json)
                VALUES ('abertura_direta_fifa14', 'project', ?, ?)
                """,
                (
                    f"FIFA 14 '{project_name}' carregado com {total_jogadores} jogador(es).",
                    json.dumps(
                        {
                            "total_jogadores": total_jogadores,
                            "fifa_path": str(db_path),
                            "lan_db_path": str(lan_path) if lan_path else None,
                        },
                        ensure_ascii=False,
                    ),
                ),
            )
            conn.commit()
    except T3DBError as exc:
        _delete_project_files(project_db_path)
        raise HTTPException(
            status_code=500,
            detail=[{"campo": "fifa_path", "mensagem": f"Erro ao ler fifa_ng_db.db: {exc}"}],
        ) from exc

    return {
        "status": "opened",
        "reused": False,
        "id": project_id,
        "nome": project_name,
        "total_jogadores": total_jogadores,
        "fifa_path": str(db_path.resolve()),
        "meta_path": str(meta_path.resolve()),
        "lan_db_path": str(lan_path.resolve()) if lan_path else None,
    }


@router.delete("/projects/{project_id}")
def delete_project(project_id: str) -> dict[str, Any]:
    """Remove apenas o projeto SQLite isolado e seus assets (nunca altera o FIFA 14 original)."""
    db_path = _resolve_project_db(project_id)
    assets_dir = PROJECTS_DIR / f"{project_id}_assets"
    _delete_project_files(db_path, assets_dir)
    return {"deleted": True, "id": project_id}


@router.get("/projects/{project_id}/players")
def list_players(
    project_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    search: str = Query(""),
    team_id: int | None = Query(None),
    position: int | None = Query(None),
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    """Lista jogadores paginados a partir da view `vw_players_grid`."""
    where_clauses: list[str] = []
    params: list[Any] = []

    order_sql = "ORDER BY v.overallrating DESC, v.playerid ASC"
    order_params: list[Any] = []

    term = search.strip()
    if term:
        like = f"%{term}%"
        if term.isdigit():
            where_clauses.append(
                "(CAST(v.playerid AS TEXT) LIKE ? OR v.display_name LIKE ? OR v.firstname LIKE ? OR v.lastname LIKE ? OR v.commonname LIKE ?)"
            )
            params.extend([f"{term}%", like, like, like, like])
            order_sql = (
                "ORDER BY CASE WHEN v.playerid = ? THEN 0 "
                "WHEN CAST(v.playerid AS TEXT) LIKE ? THEN 1 ELSE 2 END, "
                "v.overallrating DESC, v.playerid ASC"
            )
            order_params = [int(term), f"{term}%"]
        else:
            where_clauses.append(
                "(v.display_name LIKE ? OR v.firstname LIKE ? OR v.lastname LIKE ? OR v.commonname LIKE ? OR v.nationality_name LIKE ? OR v.teams LIKE ? OR CAST(v.playerid AS TEXT) LIKE ?)"
            )
            params.extend([like, like, like, like, like, like, f"{term}%"])

    if position is not None:
        where_clauses.append("v.preferredposition1 = ?")
        params.append(position)

    if team_id is not None:
        where_clauses.append(
            "EXISTS (SELECT 1 FROM teamplayerlinks tpl WHERE tpl.playerid = v.playerid AND tpl.teamid = ?)"
        )
        params.append(team_id)

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    total = conn.execute(
        f"SELECT COUNT(*) AS total FROM vw_players_grid v {where_sql}",
        params,
    ).fetchone()["total"]

    attr_select_sql = ", ".join(f"p.{col}" for col in ATTRIBUTE_COLUMNS)
    offset = (page - 1) * page_size
    rows = conn.execute(
        f"""
        SELECT
            v.playerid,
            v.display_name,
            v.overallrating,
            v.potential,
            v.preferredposition1,
            v.nationality_name,
            v.nationality,
            v.teams,
            (
                SELECT tpl.teamid
                FROM teamplayerlinks tpl
                WHERE tpl.playerid = v.playerid
                ORDER BY tpl.artificialkey ASC
                LIMIT 1
            ) AS primary_teamid,
            v.height,
            v.weight,
            v.preferredfoot,
            v.is_custom,
            v.is_modified,
            {attr_select_sql}
        FROM vw_players_grid v
        JOIN players p ON p.playerid = v.playerid
        {where_sql}
        {order_sql}
        LIMIT ? OFFSET ?
        """,
        [*params, *order_params, page_size, offset],
    ).fetchall()

    items = [
        {
            "playerid": r["playerid"],
            "nome_completo": (r["display_name"] or "").strip() or f"Jogador {r['playerid']}",
            "overallrating": r["overallrating"],
            "potential": r["potential"],
            "posicao": r["preferredposition1"],
            "nacionalidade": r["nationality_name"] or str(r["nationality"]),
            "time_principal": (r["teams"].split(", ")[0] if r["teams"] else None),
            "teamid_principal": r["primary_teamid"],
            "times": r["teams"],
            "altura": r["height"],
            "peso": r["weight"],
            "pe_preferido": r["preferredfoot"],
            "is_custom": bool(r["is_custom"]),
            "is_modified": bool(r["is_modified"]),
            **{col: r[col] for col in ATTRIBUTE_COLUMNS},
        }
        for r in rows
    ]

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items,
    }


@router.get("/projects/{project_id}/players/{playerid}")
def get_player(
    project_id: str,
    playerid: int,
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    """Retorna todos os campos editáveis do jogador + nomes, clube, face e `raw_json`."""
    row = conn.execute("SELECT * FROM players WHERE playerid = ?", (playerid,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=[{"campo": "playerid", "mensagem": f"Jogador {playerid} não encontrado."}],
        )
    return _enrich_player_detail(conn, project_id, row)


@router.patch("/projects/{project_id}/players/{playerid}")
def update_player(
    project_id: str,
    playerid: int,
    payload: dict[str, Any],
    conn: sqlite3.Connection = Depends(get_project_db),
):
    """Atualiza parcialmente um jogador validando colunas permitidas, nomes e metadados CM14."""
    existing = conn.execute("SELECT * FROM players WHERE playerid = ?", (playerid,)).fetchone()
    if existing is None:
        raise HTTPException(
            status_code=404,
            detail=[{"campo": "playerid", "mensagem": f"Jogador {playerid} não encontrado."}],
        )

    existing_dict = dict(existing)
    numeric_payload = {k: v for k, v in payload.items() if k in EDITABLE_PLAYER_COLUMNS}
    if numeric_payload:
        errors = validate_player_patch(numeric_payload)
        if errors:
            return JSONResponse(status_code=422, content={"detail": errors})

    set_parts: list[str] = []
    values: list[Any] = []
    before_snapshot: dict[str, Any] = {"is_modified": int(existing_dict["is_modified"])}
    changed_labels: list[str] = []

    for col, val in numeric_payload.items():
        before_snapshot[col] = existing_dict[col]
        set_parts.append(f"{col} = ?")
        values.append(val)
        changed_labels.append(f"{col}={val}")

    # Nomes (firstname, lastname, commonname, playerjerseyname)
    name_map = {
        "firstname": "firstnameid",
        "lastname": "lastnameid",
        "commonname": "commonnameid",
        "playerjerseyname": "playerjerseynameid",
    }
    for text_field, id_col in name_map.items():
        if text_field in payload:
            new_nid = _upsert_player_name(conn, int(existing_dict.get(id_col) or 0), str(payload[text_field] or ""))
            before_snapshot[id_col] = existing_dict[id_col]
            set_parts.append(f"{id_col} = ?")
            values.append(new_nid)
            changed_labels.append(text_field)

    # Metadados CM14 em raw_json (aparência, chuteiras, acessórios, empréstimo, data de chegada)
    if "raw_meta" in payload and isinstance(payload["raw_meta"], dict):
        try:
            raw_obj = json.loads(existing_dict.get("raw_json") or "{}")
        except (TypeError, json.JSONDecodeError):
            raw_obj = {}
        allowed_raw_keys = {
            "playerjointeamdate",
            "isloaned",
            "bodytypecode",
            "jerseysleevelengthcode",
            "jerseystylecode",
            "jerseyfit",
            "socksstylecode",
            "winteraccessories",
            "gkglovetypecode",
            "gkpants",
            "accessorycode1",
            "accessorycolourcode1",
            "accessorycode2",
            "accessorycolourcode2",
            "accessorycode3",
            "accessorycolourcode3",
            "accessorycode4",
            "accessorycolourcode4",
            "shoetypecode",
            "shoedesigncode",
            "shoecolorcode1",
            "shoecolorcode2",
            "haircolorcode",
            "skintonecode",
            "eyecolorcode",
            "facialhairtypecode",
            "facialhaircolorcode",
        }
        raw_changed = False
        for k, v in payload["raw_meta"].items():
            if k in allowed_raw_keys:
                raw_obj[k] = v
                raw_changed = True
        if raw_changed:
            before_snapshot["raw_json"] = existing_dict.get("raw_json") or "{}"
            set_parts.append("raw_json = ?")
            values.append(json.dumps(raw_obj, ensure_ascii=False))
            changed_labels.append("visual/info")

    if not set_parts:
        return JSONResponse(
            status_code=422,
            content={"detail": [{"campo": "body", "mensagem": "Nenhum campo válido enviado para atualização."}]},
        )

    set_sql = ", ".join(set_parts) + ", is_modified = 1"
    values.append(playerid)
    conn.execute(f"UPDATE players SET {set_sql} WHERE playerid = ?", values)
    conn.execute("UPDATE project_meta SET updated_at = datetime('now') WHERE id = 1")
    diff_label = ", ".join(changed_labels[:4])
    if len(changed_labels) > 4:
        diff_label += f" (+{len(changed_labels) - 4})"
    summary = f"Jogador ID {playerid} editado ({diff_label})"
    record_undo(
        conn,
        "player_update",
        "player",
        playerid,
        summary,
        {"playerid": playerid, "before": before_snapshot},
    )
    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, entity_id, message, details_json)
        VALUES ('edicao_jogador', 'player', ?, ?, ?)
        """,
        (
            playerid,
            f"Jogador {playerid} atualizado ({', '.join(changed_labels)}).",
            json.dumps({"alteracoes": payload}, ensure_ascii=False),
        ),
    )
    conn.commit()
    if "headassetid" in numeric_payload:
        invalidate_player_miniface_cache(project_id, playerid)

    updated = conn.execute("SELECT * FROM players WHERE playerid = ?", (playerid,)).fetchone()
    return _enrich_player_detail(conn, project_id, updated)


@router.post("/projects/{project_id}/players/faces/batch-import")
async def batch_import_player_faces(
    project_id: str,
    zip_file: UploadFile | None = File(None),
    files: list[UploadFile] = File(default=[]),
    overwrite: bool = Form(True),
    dry_run: bool = Form(False),
    match_headassetid: bool = Form(True),
    conn: sqlite3.Connection = Depends(get_project_db),
):
    if not SAFE_PROJECT_ID.match(project_id):
        raise HTTPException(
            status_code=422,
            detail=[{"campo": "project_id", "mensagem": "Projeto inválido."}],
        )

    batch_files: list[tuple[str, bytes]] = []
    pre_skipped: list[dict[str, Any]] = []
    source_label = "pasta"

    try:
        if zip_file is not None and (zip_file.filename or ""):
            source_label = f"ZIP: {safe_basename(zip_file.filename or 'pacote.zip')}"
            raw_zip = await zip_file.read(MAX_ZIP_BYTES + 1)
            if len(raw_zip) > MAX_ZIP_BYTES:
                raise MinifaceBatchError("O arquivo ZIP excede o limite de 100 MB.")
            batch_files, pre_skipped = extract_entries_from_zip(raw_zip)
        elif files:
            if len(files) > MAX_BATCH_FILES:
                raise MinifaceBatchError(
                    f"Limite máximo excedido: até {MAX_BATCH_FILES} imagens por envio."
                )
            total_bytes = 0
            for uf in files:
                fname = safe_basename(uf.filename or "")
                if not fname:
                    continue
                data = await uf.read(MAX_IMAGE_BYTES + 1)
                if len(data) > MAX_IMAGE_BYTES:
                    pre_skipped.append(
                        {
                            "arquivo": fname,
                            "status": "invalido",
                            "detalhe": "Imagem excede 5 MB.",
                        }
                    )
                    continue
                total_bytes += len(data)
                if total_bytes > MAX_TOTAL_UNCOMPRESSED_BYTES:
                    raise MinifaceBatchError(
                        "O tamanho total enviado excede o limite de segurança de 250 MB."
                    )
                batch_files.append((fname, data))
            source_label = f"{len(files)} arquivo(s)"
        else:
            raise MinifaceBatchError(
                "Selecione um arquivo ZIP ou uma pasta/imagens PNG, JPG ou WEBP."
            )

        return process_miniface_batch(
            conn,
            project_id,
            batch_files,
            overwrite=overwrite,
            dry_run=dry_run,
            match_headassetid=match_headassetid,
            pre_skipped=pre_skipped,
            source_label=source_label,
            projects_dir=PROJECTS_DIR,
        )
    except MinifaceBatchError as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": [{"campo": "file", "mensagem": exc.mensagem}]},
        )


@router.post("/projects/{project_id}/players/{playerid}/face")
async def upload_player_face(
    project_id: str,
    playerid: int,
    file: UploadFile = File(...),
    conn: sqlite3.Connection = Depends(get_project_db),
):
    if not SAFE_PROJECT_ID.match(project_id):
        raise HTTPException(status_code=422, detail=[{"campo": "project_id", "mensagem": "Projeto inválido."}])
    row = conn.execute("SELECT raw_json FROM players WHERE playerid = ?", (playerid,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=[{"campo": "playerid", "mensagem": "Jogador não encontrado."}])
    data = await file.read()
    if not data or len(data) > 5 * 1024 * 1024:
        return JSONResponse(status_code=422, content={"detail": [{"campo": "file", "mensagem": "Envie uma imagem válida de até 5 MB."}]})
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        ext = ".png"
    elif data.startswith(b"\xff\xd8\xff"):
        ext = ".jpg"
    elif len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext = ".webp"
    else:
        return JSONResponse(status_code=422, content={"detail": [{"campo": "file", "mensagem": "Formato inválido (use PNG, JPG ou WEBP)."}]})

    folder = (PROJECTS_DIR / f"{project_id}_assets" / "faces").resolve()
    folder.mkdir(parents=True, exist_ok=True)
    for old_ext in (".png", ".jpg", ".webp"):
        (folder / f"player_{playerid}{old_ext}").unlink(missing_ok=True)
    filename = f"player_{playerid}{ext}"
    (folder / filename).write_bytes(data)

    import time as _time

    try:
        raw_obj = json.loads(row["raw_json"] or "{}")
    except (TypeError, json.JSONDecodeError):
        raw_obj = {}
    stamp = int(_time.time())
    raw_obj["face_file"] = filename
    raw_obj["face_updated_at"] = stamp
    conn.execute("UPDATE players SET raw_json = ?, is_modified = 1 WHERE playerid = ?", (json.dumps(raw_obj, ensure_ascii=False), playerid))
    conn.commit()
    return {"has_face": True, "face_url": f"/api/projects/{project_id}/players/{playerid}/face?v={stamp}"}


@router.get("/projects/{project_id}/players/{playerid}/face")
def get_player_face(
    project_id: str,
    playerid: int,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    if not SAFE_PROJECT_ID.match(project_id):
        raise HTTPException(status_code=422, detail=[{"campo": "project_id", "mensagem": "Projeto inválido."}])
    row = conn.execute(
        "SELECT headassetid, raw_json FROM players WHERE playerid = ?", (playerid,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=[{"campo": "playerid", "mensagem": "Jogador não encontrado."}])
    try:
        raw_obj = json.loads(row["raw_json"] or "{}")
    except (TypeError, json.JSONDecodeError):
        raw_obj = {}
    fname = raw_obj.get("face_file")
    if fname:
        root = (PROJECTS_DIR / f"{project_id}_assets").resolve()
        target = (root / "faces" / Path(str(fname)).name).resolve()
        if target.is_relative_to(root) and target.is_file():
            return FileResponse(str(target), headers={"Cache-Control": "no-store"})

    game_png = get_player_miniface_png(
        conn, project_id, playerid, int(row["headassetid"] or 0)
    )
    if game_png is not None and game_png.is_file():
        return FileResponse(
            str(game_png),
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=3600"},
        )
    raise HTTPException(status_code=404, detail=[{"campo": "face", "mensagem": "Foto não encontrada."}])


@router.delete("/projects/{project_id}/players/{playerid}/face")
def delete_player_face(
    project_id: str,
    playerid: int,
    conn: sqlite3.Connection = Depends(get_project_db),
):
    if not SAFE_PROJECT_ID.match(project_id):
        raise HTTPException(status_code=422, detail=[{"campo": "project_id", "mensagem": "Projeto inválido."}])
    row = conn.execute("SELECT raw_json FROM players WHERE playerid = ?", (playerid,)).fetchone()
    if row is None:
        return {"deleted": True}
    try:
        raw_obj = json.loads(row["raw_json"] or "{}")
    except (TypeError, json.JSONDecodeError):
        raw_obj = {}
    fname = raw_obj.pop("face_file", None)
    conn.execute("UPDATE players SET raw_json = ? WHERE playerid = ?", (json.dumps(raw_obj, ensure_ascii=False), playerid))
    conn.commit()
    if fname:
        root = (PROJECTS_DIR / f"{project_id}_assets").resolve()
        target = (root / "faces" / Path(str(fname)).name).resolve()
        if target.is_relative_to(root):
            target.unlink(missing_ok=True)
    return {"deleted": True}


@router.delete("/projects/{project_id}/players/{playerid}")
def delete_player(
    project_id: str,
    playerid: int,
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    """Exclui o jogador em cascata, limpa `playernames` órfãos e devolve IDs ao `id_pool`."""
    player = conn.execute("SELECT * FROM players WHERE playerid = ?", (playerid,)).fetchone()
    if player is None:
        raise HTTPException(
            status_code=404,
            detail=[{"campo": "playerid", "mensagem": f"Jogador {playerid} não encontrado."}],
        )

    player_snapshot = dict(player)
    candidate_name_ids = {
        int(player["firstnameid"]),
        int(player["lastnameid"]),
        int(player["commonnameid"]),
        int(player["playerjerseynameid"]),
    }
    candidate_name_ids.discard(0)

    links_snapshot = [
        dict(lr)
        for lr in conn.execute(
            "SELECT * FROM teamplayerlinks WHERE playerid = ?", (playerid,)
        ).fetchall()
    ]
    names_snapshot = [
        dict(nr)
        for nr in conn.execute(
            f"SELECT * FROM playernames WHERE nameid IN ({','.join(['?'] * len(candidate_name_ids))})",
            list(candidate_name_ids),
        ).fetchall()
    ] if candidate_name_ids else []
    removed_links = len(links_snapshot)

    # ON DELETE CASCADE remove automaticamente os registros em teamplayerlinks
    conn.execute("DELETE FROM players WHERE playerid = ?", (playerid,))

    # Limpa playernames órfãos e devolve nameid ao pool
    removed_names: list[int] = []
    for name_id in sorted(candidate_name_ids):
        still_used = conn.execute(
            """
            SELECT 1 FROM players
            WHERE firstnameid = ? OR lastnameid = ? OR commonnameid = ? OR playerjerseynameid = ?
            LIMIT 1
            """,
            (name_id, name_id, name_id, name_id),
        ).fetchone()
        if still_used is None:
            conn.execute("DELETE FROM playernames WHERE nameid = ?", (name_id,))
            conn.execute(
                "INSERT OR IGNORE INTO id_pool (entity_type, entity_id) VALUES ('name', ?)",
                (name_id,),
            )
            removed_names.append(name_id)

    # Devolve playerid ao pool se for jogador customizado
    returned_player_id = False
    if player["is_custom"] == 1:
        conn.execute(
            "INSERT OR IGNORE INTO id_pool (entity_type, entity_id) VALUES ('player', ?)",
            (playerid,),
        )
        returned_player_id = True

    record_undo(
        conn,
        "player_delete",
        "player",
        playerid,
        f"Jogador ID {playerid} excluído",
        {
            "player": player_snapshot,
            "links": links_snapshot,
            "names": names_snapshot,
        },
    )
    conn.execute("UPDATE project_meta SET updated_at = datetime('now') WHERE id = 1")
    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, entity_id, message, details_json)
        VALUES ('exclusao_jogador', 'player', ?, ?, ?)
        """,
        (
            playerid,
            f"Jogador {playerid} excluído ({removed_links} vínculo(s) removido(s), {len(removed_names)} nome(s) órfão(s) limpo(s)).",
            json.dumps(
                {
                    "vinculos_removidos": removed_links,
                    "nomes_removidos": removed_names,
                    "playerid_devolvido_ao_pool": returned_player_id,
                },
                ensure_ascii=False,
            ),
        ),
    )
    conn.commit()

    return {"deleted": True, "playerid": playerid}


@router.post("/projects/{project_id}/validate")
def validate_current_project(
    project_id: str,
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    """Executa todas as regras do validator.py sobre o projeto SQLite atual."""
    return validate_project(conn)
