"""Rotas FastAPI para gerenciamento de projetos, jogadores e validação."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Generator

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.app.db.init_db import get_connection, init_project_db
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
    """Dependency injection: abre uma conexão SQLite isolada por request e fecha ao final."""
    db_path = _resolve_project_db(project_id)
    conn = get_connection(db_path)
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


def _format_player_detail(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    raw_str = data.get("raw_json", "{}")
    try:
        data["raw_json"] = json.loads(raw_str) if isinstance(raw_str, str) else raw_str
    except json.JSONDecodeError:
        data["raw_json"] = {}
    return data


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
    known_league_cols = {"leagueid", "leaguename", "leagueabbr", "countryid", "level"}
    for lg in league_rows:
        lid = _to_int(lg.get("leagueid"), -1)
        if lid <= 0:
            continue
        cid = _to_int(lg.get("countryid"), 0)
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
                t.get("leagueid"),
                nat_id if nat_id > 0 else None,
                t.get("assetid"),
                t.get("homestadium"),
                _to_int(t.get("transferbudget"), 0),
                dom,
                intl,
                _split_raw(t, known_team_cols),
            ),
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

    return imported_players


@router.get("/projects")
def list_projects() -> list[dict[str, Any]]:
    """Lista todos os projetos SQLite disponíveis na pasta `projects/`."""
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    result: list[dict[str, Any]] = []
    for db_file in sorted(PROJECTS_DIR.glob("*.sqlite")):
        try:
            with get_connection(db_file) as conn:
                meta = conn.execute(
                    "SELECT project_name, fifa_install_path, created_at FROM project_meta WHERE id = 1"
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
            }
        )
    return result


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
        with get_connection(project_db_path) as conn:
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
        project_db_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=500,
            detail=[{"campo": "fifa_path", "mensagem": f"Erro ao ler fifa_ng_db.db: {exc}"}],
        ) from exc

    return {
        "id": project_id,
        "nome": body.nome.strip(),
        "total_jogadores": total_jogadores,
    }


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
    """Retorna todos os campos editáveis do jogador + `raw_json` decodificado."""
    row = conn.execute("SELECT * FROM players WHERE playerid = ?", (playerid,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=[{"campo": "playerid", "mensagem": f"Jogador {playerid} não encontrado."}],
        )
    return _format_player_detail(row)


@router.patch("/projects/{project_id}/players/{playerid}")
def update_player(
    project_id: str,
    playerid: int,
    payload: dict[str, Any],
    conn: sqlite3.Connection = Depends(get_project_db),
):
    """Atualiza parcialmente um jogador validando colunas permitidas e limites."""
    existing = conn.execute("SELECT playerid FROM players WHERE playerid = ?", (playerid,)).fetchone()
    if existing is None:
        raise HTTPException(
            status_code=404,
            detail=[{"campo": "playerid", "mensagem": f"Jogador {playerid} não encontrado."}],
        )

    errors = validate_player_patch(payload)
    if errors:
        return JSONResponse(status_code=422, content={"detail": errors})

    # Segurança dupla: garante apenas nomes de colunas pertencentes à allowlist
    fields = [k for k in payload.keys() if k in EDITABLE_PLAYER_COLUMNS]
    set_clause = ", ".join(f"{col} = ?" for col in fields) + ", is_modified = 1"
    values = [payload[col] for col in fields] + [playerid]

    conn.execute(f"UPDATE players SET {set_clause} WHERE playerid = ?", values)
    conn.execute("UPDATE project_meta SET updated_at = datetime('now') WHERE id = 1")
    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, entity_id, message, details_json)
        VALUES ('edicao_jogador', 'player', ?, ?, ?)
        """,
        (
            playerid,
            f"Jogador {playerid} atualizado ({', '.join(fields)}).",
            json.dumps({"alteracoes": payload}, ensure_ascii=False),
        ),
    )
    conn.commit()

    updated = conn.execute("SELECT * FROM players WHERE playerid = ?", (playerid,)).fetchone()
    return _format_player_detail(updated)


@router.delete("/projects/{project_id}/players/{playerid}")
def delete_player(
    project_id: str,
    playerid: int,
    conn: sqlite3.Connection = Depends(get_project_db),
) -> dict[str, Any]:
    """Exclui o jogador em cascata, limpa `playernames` órfãos e devolve IDs ao `id_pool`."""
    player = conn.execute(
        """
        SELECT playerid, firstnameid, lastnameid, commonnameid, playerjerseynameid, is_custom
        FROM players
        WHERE playerid = ?
        """,
        (playerid,),
    ).fetchone()
    if player is None:
        raise HTTPException(
            status_code=404,
            detail=[{"campo": "playerid", "mensagem": f"Jogador {playerid} não encontrado."}],
        )

    candidate_name_ids = {
        int(player["firstnameid"]),
        int(player["lastnameid"]),
        int(player["commonnameid"]),
        int(player["playerjerseynameid"]),
    }
    candidate_name_ids.discard(0)

    removed_links = conn.execute(
        "SELECT COUNT(*) AS total FROM teamplayerlinks WHERE playerid = ?",
        (playerid,),
    ).fetchone()["total"]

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
