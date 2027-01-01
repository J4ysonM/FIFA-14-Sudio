"""Serviço SQLite para gerenciamento de ligas, clubes, uniformes (kits) e logos."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
KIT_TYPES = ("home", "away", "gk", "third")
KIT_PATTERNS = ("solid", "stripes_v", "stripes_h", "sash", "halves", "sleeves")

# Nomes conhecidos de ligas clássicas do FIFA 14 para fallback quando a tabela `leagues`
# ainda não foi importada em projetos existentes.
KNOWN_FIFA14_LEAGUES: dict[int, tuple[str, str, int | None]] = {
    1: ("Superligaen", "DEN", 13),
    4: ("Pro League", "BEL", 7),
    7: ("Liga do Brasil", "BRA", 54),
    10: ("Eredivisie", "NED", 34),
    13: ("Barclays Premier League", "ENG", 14),
    14: ("npower Championship", "ENG2", 14),
    16: ("Ligue 1", "FRA", 18),
    17: ("Ligue 2", "FRA2", 18),
    19: ("Bundesliga", "GER", 21),
    20: ("2. Bundesliga", "GER2", 21),
    31: ("Serie A", "ITA", 27),
    32: ("Serie B", "ITA2", 27),
    39: ("Major League Soccer", "MLS", 95),
    41: ("Tippeligaen", "NOR", 36),
    50: ("Scottish Premier League", "SCO", 42),
    53: ("Liga BBVA", "ESP", 45),
    54: ("Liga Adelante", "ESP2", 45),
    56: ("Allsvenskan", "SWE", 46),
    60: ("Football League 1", "ENG3", 14),
    61: ("Football League 2", "ENG4", 14),
    63: ("Super League", "GRE", 22),
    65: ("Airtricity League", "IRL", 25),
    66: ("Ekstraklasa", "POL", 37),
    67: ("Russian League", "RUS", 40),
    68: ("Süper Lig", "TUR", 48),
    76: ("Rest of World", "ROW", None),
    78: ("International", "INT", None),
    80: ("Österreichische Bundesliga", "AUT", 4),
    83: ("K League Classic", "KOR", 167),
    189: ("Raiffeisen Super League", "SUI", 47),
    308: ("Liga Zon Sagres", "POR", 38),
    335: ("Categoría Primera A", "COL", 56),
    336: ("Primera División (Chile)", "CHI", 55),
    341: ("Liga Bancomer MX", "MEX", 83),
    350: ("ALJ League", "KSA", 183),
    351: ("Hyundai A-League", "AUS", 195),
    353: ("Primera División", "ARG", 52),
}

DEFAULT_KIT_CONFIGS: dict[str, dict[str, Any]] = {
    "home": {
        "color1": "#1d4ed8",
        "color2": "#ffffff",
        "color3": "#0f172a",
        "collar_type": 0,
        "pattern": "solid",
        "number_color": "#ffffff",
        "name_color": "#ffffff",
    },
    "away": {
        "color1": "#ffffff",
        "color2": "#1d4ed8",
        "color3": "#0f172a",
        "collar_type": 0,
        "pattern": "solid",
        "number_color": "#111827",
        "name_color": "#111827",
    },
    "gk": {
        "color1": "#16a34a",
        "color2": "#052e16",
        "color3": "#052e16",
        "collar_type": 0,
        "pattern": "sleeves",
        "number_color": "#ffffff",
        "name_color": "#ffffff",
    },
    "third": {
        "color1": "#111827",
        "color2": "#eab308",
        "color3": "#111827",
        "collar_type": 0,
        "pattern": "stripes_v",
        "number_color": "#fef08a",
        "name_color": "#fef08a",
    },
}


class ClubServiceError(Exception):
    """Erro de regra de negócio/validação para ligas, clubes e kits."""

    def __init__(self, campo: str, mensagem: str, status_code: int = 422) -> None:
        super().__init__(mensagem)
        self.campo = campo
        self.mensagem = mensagem
        self.status_code = status_code


def _valid_hex(value: Any, campo: str) -> str:
    if not isinstance(value, str) or not HEX_COLOR_RE.match(value.strip()):
        raise ClubServiceError(campo, "Use uma cor hexadecimal válida (ex: #1d4ed8).")
    return value.strip().lower()


def _valid_int(value: Any, campo: str, min_v: int, max_v: int) -> int:
    if isinstance(value, bool):
        raise ClubServiceError(campo, f"O campo '{campo}' deve ser um número inteiro.")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ClubServiceError(campo, f"O campo '{campo}' deve ser um número inteiro.") from exc
    if parsed < min_v or parsed > max_v:
        raise ClubServiceError(campo, f"'{campo}' deve estar entre {min_v} e {max_v}.")
    return parsed


def ensure_club_tables(conn: sqlite3.Connection) -> None:
    """Cria tabelas auxiliares de ligas, kits e logos sem alterar o schema.sql base."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS leagues (
            leagueid    INTEGER PRIMARY KEY,
            leaguename  TEXT    NOT NULL,
            leagueabbr  TEXT,
            nationid    INTEGER,
            level       INTEGER NOT NULL DEFAULT 1,
            is_custom   INTEGER NOT NULL DEFAULT 0 CHECK (is_custom IN (0, 1)),
            is_modified INTEGER NOT NULL DEFAULT 0 CHECK (is_modified IN (0, 1)),
            raw_json    TEXT    NOT NULL DEFAULT '{}',
            FOREIGN KEY (nationid) REFERENCES nations(nationid) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS team_kits (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            teamid       INTEGER NOT NULL,
            kit_type     TEXT    NOT NULL CHECK (kit_type IN ('home', 'away', 'gk', 'third')),
            color1       TEXT    NOT NULL DEFAULT '#1d4ed8',
            color2       TEXT    NOT NULL DEFAULT '#ffffff',
            color3       TEXT    NOT NULL DEFAULT '#0f172a',
            collar_type  INTEGER NOT NULL DEFAULT 0,
            pattern      TEXT    NOT NULL DEFAULT 'solid'
                                 CHECK (pattern IN ('solid', 'stripes_v', 'stripes_h', 'sash', 'halves', 'sleeves')),
            number_color TEXT    NOT NULL DEFAULT '#ffffff',
            name_color   TEXT    NOT NULL DEFAULT '#ffffff',
            image_path   TEXT,
            is_modified  INTEGER NOT NULL DEFAULT 0 CHECK (is_modified IN (0, 1)),
            updated_at   TEXT    NOT NULL DEFAULT (datetime('now')),
            UNIQUE (teamid, kit_type),
            FOREIGN KEY (teamid) REFERENCES teams(teamid) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS team_assets (
            teamid     INTEGER PRIMARY KEY,
            logo_path  TEXT,
            updated_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (teamid) REFERENCES teams(teamid) ON DELETE CASCADE
        );
        """
    )

    # Sincroniza ligas já referenciadas em `teams` caso ainda não estejam em `leagues`
    missing_rows = conn.execute(
        """
        SELECT DISTINCT t.leagueid
        FROM teams t
        WHERE t.leagueid IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM leagues l WHERE l.leagueid = t.leagueid)
        ORDER BY t.leagueid ASC
        """
    ).fetchall()

    if missing_rows:
        existing_nations = {
            int(r["nationid"]) for r in conn.execute("SELECT nationid FROM nations").fetchall()
        }
        for r in missing_rows:
            lid = int(r["leagueid"])
            known = KNOWN_FIFA14_LEAGUES.get(lid)
            if known:
                name, abbr, nationid = known
                safe_nation = nationid if (nationid in existing_nations) else None
            else:
                name, abbr, safe_nation = f"Liga {lid}", f"L{lid}", None
            conn.execute(
                """
                INSERT OR IGNORE INTO leagues (leagueid, leaguename, leagueabbr, nationid, level)
                VALUES (?, ?, ?, ?, 1)
                """,
                (lid, name, abbr, safe_nation),
            )
        conn.commit()


def list_nations(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT nationid, nationname FROM nations ORDER BY nationname ASC, nationid ASC"
    ).fetchall()
    return [{"nationid": int(r["nationid"]), "nationname": r["nationname"]} for r in rows]


def _audit(
    conn: sqlite3.Connection,
    action: str,
    entity_type: str,
    entity_id: int | None,
    message: str,
    details: dict[str, Any] | None = None,
) -> None:
    conn.execute("UPDATE project_meta SET updated_at = datetime('now') WHERE id = 1")
    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, entity_id, message, details_json)
        VALUES (?, ?, ?, ?, ?)
        """,
        (action, entity_type, entity_id, message, json.dumps(details or {}, ensure_ascii=False)),
    )


# ---------------------------------------------------------------------------
# Ligas
# ---------------------------------------------------------------------------


def list_leagues(conn: sqlite3.Connection, search: str = "") -> list[dict[str, Any]]:
    ensure_club_tables(conn)
    term = search.strip()
    params: list[Any] = []
    where_sql = ""
    if term:
        like = f"%{term}%"
        where_sql = (
            "WHERE (l.leaguename LIKE ? OR COALESCE(l.leagueabbr, '') LIKE ? OR CAST(l.leagueid AS TEXT) LIKE ?)"
        )
        params = [like, like, f"{term}%"]

    rows = conn.execute(
        f"""
        SELECT
            l.leagueid,
            l.leaguename,
            l.leagueabbr,
            l.nationid,
            n.nationname AS nation_name,
            l.level,
            l.is_custom,
            l.is_modified,
            COUNT(t.teamid) AS club_count
        FROM leagues l
        LEFT JOIN nations n ON n.nationid = l.nationid
        LEFT JOIN teams t ON t.leagueid = l.leagueid
        {where_sql}
        GROUP BY l.leagueid
        ORDER BY club_count DESC, l.leaguename ASC
        """,
        params,
    ).fetchall()

    return [
        {
            "leagueid": int(r["leagueid"]),
            "leaguename": r["leaguename"],
            "leagueabbr": r["leagueabbr"] or "",
            "nationid": int(r["nationid"]) if r["nationid"] is not None else None,
            "nation_name": r["nation_name"] or "Internacional",
            "level": int(r["level"]),
            "is_custom": bool(r["is_custom"]),
            "is_modified": bool(r["is_modified"]),
            "club_count": int(r["club_count"]),
        }
        for r in rows
    ]


def create_league(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    ensure_club_tables(conn)
    name = str(payload.get("leaguename") or "").strip()
    if not name or len(name) > 80:
        raise ClubServiceError("leaguename", "Informe o nome da liga (1 a 80 caracteres).")

    abbr = str(payload.get("leagueabbr") or "").strip().upper()[:10] or None
    level = _valid_int(payload.get("level", 1), "level", 1, 10)

    nationid_raw = payload.get("nationid")
    nationid: int | None = None
    if nationid_raw not in (None, "", 0):
        nationid = _valid_int(nationid_raw, "nationid", 1, 9999)
        if conn.execute("SELECT 1 FROM nations WHERE nationid = ?", (nationid,)).fetchone() is None:
            raise ClubServiceError("nationid", f"Nação {nationid} não encontrada.")

    requested_id = payload.get("leagueid")
    if requested_id not in (None, ""):
        leagueid = _valid_int(requested_id, "leagueid", 1, 99999)
        if conn.execute("SELECT 1 FROM leagues WHERE leagueid = ?", (leagueid,)).fetchone():
            raise ClubServiceError("leagueid", f"Já existe uma liga com ID {leagueid}.", 409)
    else:
        row = conn.execute(
            "SELECT COALESCE(MAX(leagueid), 8999) AS max_id FROM leagues WHERE leagueid >= 9000"
        ).fetchone()
        leagueid = max(9000, int(row["max_id"]) + 1)

    conn.execute(
        """
        INSERT INTO leagues (leagueid, leaguename, leagueabbr, nationid, level, is_custom, is_modified)
        VALUES (?, ?, ?, ?, ?, 1, 1)
        """,
        (leagueid, name, abbr, nationid, level),
    )
    _audit(conn, "criacao_liga", "league", leagueid, f"Liga '{name}' criada (ID {leagueid}).", payload)
    conn.commit()
    return [l for l in list_leagues(conn) if l["leagueid"] == leagueid][0]


def update_league(conn: sqlite3.Connection, leagueid: int, payload: dict[str, Any]) -> dict[str, Any]:
    ensure_club_tables(conn)
    existing = conn.execute("SELECT * FROM leagues WHERE leagueid = ?", (leagueid,)).fetchone()
    if existing is None:
        raise ClubServiceError("leagueid", f"Liga {leagueid} não encontrada.", 404)

    updates: dict[str, Any] = {}
    if "leaguename" in payload:
        name = str(payload["leaguename"] or "").strip()
        if not name or len(name) > 80:
            raise ClubServiceError("leaguename", "Informe o nome da liga (1 a 80 caracteres).")
        updates["leaguename"] = name

    if "leagueabbr" in payload:
        abbr = str(payload["leagueabbr"] or "").strip().upper()[:10]
        updates["leagueabbr"] = abbr or None

    if "level" in payload:
        updates["level"] = _valid_int(payload["level"], "level", 1, 10)

    if "nationid" in payload:
        nid = payload["nationid"]
        if nid in (None, "", 0):
            updates["nationid"] = None
        else:
            parsed_nid = _valid_int(nid, "nationid", 1, 9999)
            if conn.execute("SELECT 1 FROM nations WHERE nationid = ?", (parsed_nid,)).fetchone() is None:
                raise ClubServiceError("nationid", f"Nação {parsed_nid} não encontrada.")
            updates["nationid"] = parsed_nid

    if not updates:
        raise ClubServiceError("body", "Nenhum campo válido enviado para atualização da liga.")

    set_sql = ", ".join(f"{k} = ?" for k in updates) + ", is_modified = 1"
    conn.execute(f"UPDATE leagues SET {set_sql} WHERE leagueid = ?", [*updates.values(), leagueid])
    _audit(conn, "edicao_liga", "league", leagueid, f"Liga {leagueid} atualizada.", updates)
    conn.commit()
    return [l for l in list_leagues(conn) if l["leagueid"] == leagueid][0]


def delete_league(conn: sqlite3.Connection, leagueid: int) -> dict[str, Any]:
    ensure_club_tables(conn)
    existing = conn.execute("SELECT leaguename FROM leagues WHERE leagueid = ?", (leagueid,)).fetchone()
    if existing is None:
        raise ClubServiceError("leagueid", f"Liga {leagueid} não encontrada.", 404)

    detached = conn.execute(
        "SELECT COUNT(*) AS total FROM teams WHERE leagueid = ?", (leagueid,)
    ).fetchone()["total"]
    conn.execute("UPDATE teams SET leagueid = NULL WHERE leagueid = ?", (leagueid,))
    conn.execute("DELETE FROM leagues WHERE leagueid = ?", (leagueid,))
    _audit(
        conn,
        "exclusao_liga",
        "league",
        leagueid,
        f"Liga '{existing['leaguename']}' removida ({detached} clube(s) desvinculado(s)).",
        {"clubes_desvinculados": int(detached)},
    )
    conn.commit()
    return {"deleted": True, "leagueid": leagueid, "clubes_desvinculados": int(detached)}


# ---------------------------------------------------------------------------
# Clubes e Kits
# ---------------------------------------------------------------------------


def _serialize_kits(conn: sqlite3.Connection, teamid: int, project_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM team_kits WHERE teamid = ?",
        (teamid,),
    ).fetchall()
    by_type = {r["kit_type"]: r for r in rows}

    result: list[dict[str, Any]] = []
    for ktype in KIT_TYPES:
        r = by_type.get(ktype)
        defaults = DEFAULT_KIT_CONFIGS[ktype]
        if r is not None:
            has_image = bool(r["image_path"])
            updated_at = r["updated_at"]
            result.append(
                {
                    "kit_type": ktype,
                    "color1": r["color1"],
                    "color2": r["color2"],
                    "color3": r["color3"],
                    "collar_type": int(r["collar_type"]),
                    "pattern": r["pattern"],
                    "number_color": r["number_color"],
                    "name_color": r["name_color"],
                    "has_image": has_image,
                    "image_url": (
                        f"/api/projects/{project_id}/clubs/{teamid}/kits/{ktype}/image?v={updated_at}"
                        if has_image
                        else None
                    ),
                    "is_modified": bool(r["is_modified"]),
                }
            )
        else:
            result.append(
                {
                    "kit_type": ktype,
                    **defaults,
                    "has_image": False,
                    "image_url": None,
                    "is_modified": False,
                }
            )
    return result


def list_clubs(
    conn: sqlite3.Connection,
    project_id: str,
    search: str = "",
    league_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    ensure_club_tables(conn)
    where_clauses: list[str] = []
    params: list[Any] = []
    order_sql = "ORDER BY t.domesticprestige DESC, t.teamname ASC"
    order_params: list[Any] = []

    term = search.strip()
    if term:
        like = f"%{term}%"
        if term.isdigit():
            where_clauses.append(
                "(CAST(t.teamid AS TEXT) LIKE ? OR t.teamname LIKE ? OR COALESCE(t.teamnameabbr, '') LIKE ?)"
            )
            params.extend([f"{term}%", like, like])
            order_sql = (
                "ORDER BY CASE WHEN t.teamid = ? THEN 0 WHEN CAST(t.teamid AS TEXT) LIKE ? THEN 1 ELSE 2 END, "
                "t.domesticprestige DESC, t.teamname ASC"
            )
            order_params = [int(term), f"{term}%"]
        else:
            where_clauses.append(
                "(t.teamname LIKE ? OR COALESCE(t.teamnameabbr, '') LIKE ? OR COALESCE(l.leaguename, '') LIKE ?)"
            )
            params.extend([like, like, like])

    if league_id is not None:
        if league_id == 0:
            where_clauses.append("t.leagueid IS NULL")
        else:
            where_clauses.append("t.leagueid = ?")
            params.append(league_id)

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    total = conn.execute(
        f"""
        SELECT COUNT(*) AS total
        FROM teams t
        LEFT JOIN leagues l ON l.leagueid = t.leagueid
        {where_sql}
        """,
        params,
    ).fetchone()["total"]

    offset = (page - 1) * page_size
    rows = conn.execute(
        f"""
        SELECT
            t.teamid,
            t.teamname,
            t.teamnameabbr,
            t.leagueid,
            l.leaguename AS league_name,
            t.nationid,
            n.nationname AS nation_name,
            t.assetid,
            t.homestadium,
            t.transferbudget,
            t.domesticprestige,
            t.internationalprestige,
            t.raw_json,
            ta.logo_path,
            ta.updated_at AS logo_updated_at,
            (SELECT COUNT(*) FROM teamplayerlinks tpl WHERE tpl.teamid = t.teamid) AS player_count
        FROM teams t
        LEFT JOIN leagues l ON l.leagueid = t.leagueid
        LEFT JOIN nations n ON n.nationid = t.nationid
        LEFT JOIN team_assets ta ON ta.teamid = t.teamid
        {where_sql}
        {order_sql}
        LIMIT ? OFFSET ?
        """,
        [*params, *order_params, page_size, offset],
    ).fetchall()

    items: list[dict[str, Any]] = []
    for r in rows:
        try:
            raw_obj = json.loads(r["raw_json"] or "{}")
        except json.JSONDecodeError:
            raw_obj = {}
        has_logo = bool(r["logo_path"])
        items.append(
            {
                "teamid": int(r["teamid"]),
                "teamname": r["teamname"],
                "teamnameabbr": r["teamnameabbr"] or "",
                "leagueid": int(r["leagueid"]) if r["leagueid"] is not None else None,
                "league_name": r["league_name"] or "Sem liga",
                "nationid": int(r["nationid"]) if r["nationid"] is not None else None,
                "nation_name": r["nation_name"] or "—",
                "assetid": int(r["assetid"]) if r["assetid"] is not None else int(r["teamid"]),
                "homestadium": int(r["homestadium"]) if r["homestadium"] is not None else None,
                "transferbudget": int(r["transferbudget"]),
                "domesticprestige": int(r["domesticprestige"]),
                "internationalprestige": int(r["internationalprestige"]),
                "player_count": int(r["player_count"]),
                "is_custom": bool(raw_obj.get("is_custom")),
                "is_modified": bool(raw_obj.get("is_modified")),
                "has_logo": has_logo,
                "logo_url": (
                    f"/api/projects/{project_id}/clubs/{int(r['teamid'])}/logo?v={r['logo_updated_at']}"
                    if has_logo
                    else None
                ),
            }
        )

    return {"total": int(total), "page": page, "page_size": page_size, "items": items}


def get_club_detail(conn: sqlite3.Connection, project_id: str, teamid: int) -> dict[str, Any]:
    ensure_club_tables(conn)
    r = conn.execute(
        """
        SELECT
            t.*,
            l.leaguename AS league_name,
            n.nationname AS nation_name,
            ta.logo_path,
            ta.updated_at AS logo_updated_at
        FROM teams t
        LEFT JOIN leagues l ON l.leagueid = t.leagueid
        LEFT JOIN nations n ON n.nationid = t.nationid
        LEFT JOIN team_assets ta ON ta.teamid = t.teamid
        WHERE t.teamid = ?
        """,
        (teamid,),
    ).fetchone()
    if r is None:
        raise ClubServiceError("teamid", f"Clube {teamid} não encontrado.", 404)

    squad_rows = conn.execute(
        """
        SELECT
            tpl.playerid,
            tpl.jerseynumber,
            tpl.position,
            tpl.is_captain,
            v.display_name,
            v.overallrating,
            v.preferredposition1
        FROM teamplayerlinks tpl
        JOIN vw_players_grid v ON v.playerid = tpl.playerid
        WHERE tpl.teamid = ?
        ORDER BY v.overallrating DESC, tpl.jerseynumber ASC
        LIMIT 60
        """,
        (teamid,),
    ).fetchall()

    try:
        raw_obj = json.loads(r["raw_json"] or "{}")
    except json.JSONDecodeError:
        raw_obj = {}

    has_logo = bool(r["logo_path"])
    return {
        "teamid": int(r["teamid"]),
        "teamname": r["teamname"],
        "teamnameabbr": r["teamnameabbr"] or "",
        "leagueid": int(r["leagueid"]) if r["leagueid"] is not None else None,
        "league_name": r["league_name"] or "Sem liga",
        "nationid": int(r["nationid"]) if r["nationid"] is not None else None,
        "nation_name": r["nation_name"] or "—",
        "assetid": int(r["assetid"]) if r["assetid"] is not None else int(r["teamid"]),
        "homestadium": int(r["homestadium"]) if r["homestadium"] is not None else None,
        "transferbudget": int(r["transferbudget"]),
        "domesticprestige": int(r["domesticprestige"]),
        "internationalprestige": int(r["internationalprestige"]),
        "is_custom": bool(raw_obj.get("is_custom")),
        "is_modified": bool(raw_obj.get("is_modified")),
        "has_logo": has_logo,
        "logo_url": (
            f"/api/projects/{project_id}/clubs/{teamid}/logo?v={r['logo_updated_at']}"
            if has_logo
            else None
        ),
        "kits": _serialize_kits(conn, teamid, project_id),
        "squad": [
            {
                "playerid": int(sr["playerid"]),
                "nome_completo": (sr["display_name"] or "").strip() or f"Jogador {sr['playerid']}",
                "overallrating": int(sr["overallrating"]),
                "posicao": int(sr["preferredposition1"]),
                "jerseynumber": int(sr["jerseynumber"]),
                "is_captain": bool(sr["is_captain"]),
            }
            for sr in squad_rows
        ],
    }


def create_club(conn: sqlite3.Connection, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    ensure_club_tables(conn)
    name = str(payload.get("teamname") or "").strip()
    if not name or len(name) > 80:
        raise ClubServiceError("teamname", "Informe o nome do clube (1 a 80 caracteres).")

    abbr = str(payload.get("teamnameabbr") or "").strip().upper()[:10] or name[:3].upper()
    transferbudget = _valid_int(payload.get("transferbudget", 5_000_000), "transferbudget", 0, 2_000_000_000)
    dom = _valid_int(payload.get("domesticprestige", 10), "domesticprestige", 1, 20)
    intl = _valid_int(payload.get("internationalprestige", 5), "internationalprestige", 1, 20)

    leagueid_raw = payload.get("leagueid")
    leagueid: int | None = None
    if leagueid_raw not in (None, "", 0):
        leagueid = _valid_int(leagueid_raw, "leagueid", 1, 99999)
        if conn.execute("SELECT 1 FROM leagues WHERE leagueid = ?", (leagueid,)).fetchone() is None:
            raise ClubServiceError("leagueid", f"Liga {leagueid} não encontrada.")

    nationid_raw = payload.get("nationid")
    nationid: int | None = None
    if nationid_raw not in (None, "", 0):
        nationid = _valid_int(nationid_raw, "nationid", 1, 9999)
        if conn.execute("SELECT 1 FROM nations WHERE nationid = ?", (nationid,)).fetchone() is None:
            raise ClubServiceError("nationid", f"Nação {nationid} não encontrada.")

    requested_id = payload.get("teamid")
    if requested_id not in (None, ""):
        teamid = _valid_int(requested_id, "teamid", 1, 999999)
        if conn.execute("SELECT 1 FROM teams WHERE teamid = ?", (teamid,)).fetchone():
            raise ClubServiceError("teamid", f"Já existe um clube com ID {teamid}.", 409)
    else:
        row = conn.execute(
            "SELECT COALESCE(MAX(teamid), 114999) AS max_id FROM teams WHERE teamid >= 115000"
        ).fetchone()
        teamid = max(115000, int(row["max_id"]) + 1)

    assetid = _valid_int(payload.get("assetid", teamid), "assetid", 1, 999999)
    raw_json = json.dumps({"is_custom": True, "is_modified": True}, ensure_ascii=False)

    conn.execute(
        """
        INSERT INTO teams (
            teamid, teamname, teamnameabbr, leagueid, nationid, assetid,
            homestadium, transferbudget, domesticprestige, internationalprestige, raw_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (teamid, name, abbr, leagueid, nationid, assetid, None, transferbudget, dom, intl, raw_json),
    )

    for ktype, cfg in DEFAULT_KIT_CONFIGS.items():
        conn.execute(
            """
            INSERT OR IGNORE INTO team_kits
                (teamid, kit_type, color1, color2, color3, collar_type, pattern, number_color, name_color, is_modified)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (
                teamid,
                ktype,
                cfg["color1"],
                cfg["color2"],
                cfg["color3"],
                cfg["collar_type"],
                cfg["pattern"],
                cfg["number_color"],
                cfg["name_color"],
            ),
        )

    _audit(conn, "criacao_clube", "team", teamid, f"Clube '{name}' adicionado (ID {teamid}).", payload)
    conn.commit()
    return get_club_detail(conn, project_id, teamid)


def update_club(
    conn: sqlite3.Connection, project_id: str, teamid: int, payload: dict[str, Any]
) -> dict[str, Any]:
    ensure_club_tables(conn)
    existing = conn.execute("SELECT * FROM teams WHERE teamid = ?", (teamid,)).fetchone()
    if existing is None:
        raise ClubServiceError("teamid", f"Clube {teamid} não encontrado.", 404)

    updates: dict[str, Any] = {}
    if "teamname" in payload:
        name = str(payload["teamname"] or "").strip()
        if not name or len(name) > 80:
            raise ClubServiceError("teamname", "Informe o nome do clube (1 a 80 caracteres).")
        updates["teamname"] = name

    if "teamnameabbr" in payload:
        updates["teamnameabbr"] = str(payload["teamnameabbr"] or "").strip().upper()[:10] or None

    if "leagueid" in payload:
        lid = payload["leagueid"]
        if lid in (None, "", 0):
            updates["leagueid"] = None
        else:
            parsed_lid = _valid_int(lid, "leagueid", 1, 99999)
            if conn.execute("SELECT 1 FROM leagues WHERE leagueid = ?", (parsed_lid,)).fetchone() is None:
                raise ClubServiceError("leagueid", f"Liga {parsed_lid} não encontrada.")
            updates["leagueid"] = parsed_lid

    if "nationid" in payload:
        nid = payload["nationid"]
        if nid in (None, "", 0):
            updates["nationid"] = None
        else:
            parsed_nid = _valid_int(nid, "nationid", 1, 9999)
            if conn.execute("SELECT 1 FROM nations WHERE nationid = ?", (parsed_nid,)).fetchone() is None:
                raise ClubServiceError("nationid", f"Nação {parsed_nid} não encontrada.")
            updates["nationid"] = parsed_nid

    if "transferbudget" in payload:
        updates["transferbudget"] = _valid_int(
            payload["transferbudget"], "transferbudget", 0, 2_000_000_000
        )
    if "domesticprestige" in payload:
        updates["domesticprestige"] = _valid_int(payload["domesticprestige"], "domesticprestige", 1, 20)
    if "internationalprestige" in payload:
        updates["internationalprestige"] = _valid_int(
            payload["internationalprestige"], "internationalprestige", 1, 20
        )

    if not updates:
        raise ClubServiceError("body", "Nenhum campo válido enviado para atualização do clube.")

    try:
        raw_obj = json.loads(existing["raw_json"] or "{}")
    except json.JSONDecodeError:
        raw_obj = {}
    raw_obj["is_modified"] = True
    updates["raw_json"] = json.dumps(raw_obj, ensure_ascii=False)

    set_sql = ", ".join(f"{k} = ?" for k in updates)
    conn.execute(f"UPDATE teams SET {set_sql} WHERE teamid = ?", [*updates.values(), teamid])
    _audit(conn, "edicao_clube", "team", teamid, f"Clube {teamid} atualizado.", payload)
    conn.commit()
    return get_club_detail(conn, project_id, teamid)


def delete_club(conn: sqlite3.Connection, teamid: int) -> dict[str, Any]:
    ensure_club_tables(conn)
    existing = conn.execute("SELECT teamname FROM teams WHERE teamid = ?", (teamid,)).fetchone()
    if existing is None:
        raise ClubServiceError("teamid", f"Clube {teamid} não encontrado.", 404)

    linked_players = conn.execute(
        "SELECT COUNT(*) AS total FROM teamplayerlinks WHERE teamid = ?", (teamid,)
    ).fetchone()["total"]

    logo_row = conn.execute("SELECT logo_path FROM team_assets WHERE teamid = ?", (teamid,)).fetchone()
    kit_rows = conn.execute(
        "SELECT image_path FROM team_kits WHERE teamid = ? AND image_path IS NOT NULL", (teamid,)
    ).fetchall()

    # ON DELETE CASCADE limpa teamplayerlinks, team_kits e team_assets (jogadores continuam salvos)
    conn.execute("DELETE FROM teams WHERE teamid = ?", (teamid,))
    _audit(
        conn,
        "exclusao_clube",
        "team",
        teamid,
        f"Clube '{existing['teamname']}' removido ({linked_players} vínculo(s) desfeito(s)).",
        {"vinculos_removidos": int(linked_players)},
    )
    conn.commit()
    return {
        "deleted": True,
        "teamid": teamid,
        "jogadores_desvinculados": int(linked_players),
        "old_logo_file": logo_row["logo_path"] if logo_row else None,
        "old_kit_files": [r["image_path"] for r in kit_rows],
    }


def upsert_kit(
    conn: sqlite3.Connection, project_id: str, teamid: int, kit_type: str, payload: dict[str, Any]
) -> dict[str, Any]:
    ensure_club_tables(conn)
    if kit_type not in KIT_TYPES:
        raise ClubServiceError("kit_type", "Tipo de uniforme inválido (use home, away, gk ou third).")
    if conn.execute("SELECT 1 FROM teams WHERE teamid = ?", (teamid,)).fetchone() is None:
        raise ClubServiceError("teamid", f"Clube {teamid} não encontrado.", 404)

    current = conn.execute(
        "SELECT * FROM team_kits WHERE teamid = ? AND kit_type = ?", (teamid, kit_type)
    ).fetchone()
    base = dict(current) if current else dict(DEFAULT_KIT_CONFIGS[kit_type])

    color1 = _valid_hex(payload.get("color1", base["color1"]), "color1")
    color2 = _valid_hex(payload.get("color2", base["color2"]), "color2")
    color3 = _valid_hex(payload.get("color3", base["color3"]), "color3")
    number_color = _valid_hex(payload.get("number_color", base["number_color"]), "number_color")
    name_color = _valid_hex(payload.get("name_color", base["name_color"]), "name_color")
    collar_type = _valid_int(payload.get("collar_type", base["collar_type"]), "collar_type", 0, 10)
    pattern = str(payload.get("pattern", base["pattern"]))
    if pattern not in KIT_PATTERNS:
        raise ClubServiceError("pattern", f"Estampa inválida. Use uma de: {', '.join(KIT_PATTERNS)}.")

    conn.execute(
        """
        INSERT INTO team_kits
            (teamid, kit_type, color1, color2, color3, collar_type, pattern, number_color, name_color, is_modified, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, datetime('now'))
        ON CONFLICT(teamid, kit_type) DO UPDATE SET
            color1 = excluded.color1,
            color2 = excluded.color2,
            color3 = excluded.color3,
            collar_type = excluded.collar_type,
            pattern = excluded.pattern,
            number_color = excluded.number_color,
            name_color = excluded.name_color,
            is_modified = 1,
            updated_at = datetime('now')
        """,
        (teamid, kit_type, color1, color2, color3, collar_type, pattern, number_color, name_color),
    )
    _audit(conn, "edicao_kit", "team_kit", teamid, f"Uniforme '{kit_type}' do clube {teamid} salvo.", payload)
    conn.commit()
    return [k for k in _serialize_kits(conn, teamid, project_id) if k["kit_type"] == kit_type][0]


def set_kit_image(
    conn: sqlite3.Connection, project_id: str, teamid: int, kit_type: str, filename: str
) -> dict[str, Any]:
    ensure_club_tables(conn)
    if kit_type not in KIT_TYPES:
        raise ClubServiceError("kit_type", "Tipo de uniforme inválido.")
    if conn.execute("SELECT 1 FROM teams WHERE teamid = ?", (teamid,)).fetchone() is None:
        raise ClubServiceError("teamid", f"Clube {teamid} não encontrado.", 404)

    defaults = DEFAULT_KIT_CONFIGS[kit_type]
    conn.execute(
        """
        INSERT INTO team_kits
            (teamid, kit_type, color1, color2, color3, collar_type, pattern, number_color, name_color, image_path, is_modified, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, datetime('now'))
        ON CONFLICT(teamid, kit_type) DO UPDATE SET
            image_path = excluded.image_path,
            is_modified = 1,
            updated_at = datetime('now')
        """,
        (
            teamid,
            kit_type,
            defaults["color1"],
            defaults["color2"],
            defaults["color3"],
            defaults["collar_type"],
            defaults["pattern"],
            defaults["number_color"],
            defaults["name_color"],
            filename,
        ),
    )
    _audit(conn, "upload_kit", "team_kit", teamid, f"Textura do uniforme '{kit_type}' atualizada.", {"arquivo": filename})
    conn.commit()
    return [k for k in _serialize_kits(conn, teamid, project_id) if k["kit_type"] == kit_type][0]


def clear_kit_image(conn: sqlite3.Connection, teamid: int, kit_type: str) -> str | None:
    ensure_club_tables(conn)
    row = conn.execute(
        "SELECT image_path FROM team_kits WHERE teamid = ? AND kit_type = ?", (teamid, kit_type)
    ).fetchone()
    old = row["image_path"] if row else None
    conn.execute(
        "UPDATE team_kits SET image_path = NULL, is_modified = 1, updated_at = datetime('now') WHERE teamid = ? AND kit_type = ?",
        (teamid, kit_type),
    )
    _audit(conn, "remocao_kit_imagem", "team_kit", teamid, f"Imagem customizada do uniforme '{kit_type}' removida.")
    conn.commit()
    return old


def set_club_logo(conn: sqlite3.Connection, project_id: str, teamid: int, filename: str) -> dict[str, Any]:
    ensure_club_tables(conn)
    if conn.execute("SELECT 1 FROM teams WHERE teamid = ?", (teamid,)).fetchone() is None:
        raise ClubServiceError("teamid", f"Clube {teamid} não encontrado.", 404)
    conn.execute(
        """
        INSERT INTO team_assets (teamid, logo_path, updated_at)
        VALUES (?, ?, datetime('now'))
        ON CONFLICT(teamid) DO UPDATE SET
            logo_path = excluded.logo_path,
            updated_at = datetime('now')
        """,
        (teamid, filename),
    )
    _audit(conn, "upload_logo", "team", teamid, f"Logo do clube {teamid} atualizado.", {"arquivo": filename})
    conn.commit()
    row = conn.execute("SELECT updated_at FROM team_assets WHERE teamid = ?", (teamid,)).fetchone()
    return {
        "has_logo": True,
        "logo_url": f"/api/projects/{project_id}/clubs/{teamid}/logo?v={row['updated_at']}",
    }


def clear_club_logo(conn: sqlite3.Connection, teamid: int) -> str | None:
    ensure_club_tables(conn)
    row = conn.execute("SELECT logo_path FROM team_assets WHERE teamid = ?", (teamid,)).fetchone()
    old = row["logo_path"] if row else None
    conn.execute("DELETE FROM team_assets WHERE teamid = ?", (teamid,))
    _audit(conn, "remocao_logo", "team", teamid, f"Logo customizado do clube {teamid} removido.")
    conn.commit()
    return old
