"""Serviço SQLite para gerenciamento de ligas, clubes, uniformes (kits) e logos."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any

from backend.app.services.fifa14_assets import (
    get_kit_texture_info,
    has_club_crest,
    has_league_logo,
)
from backend.app.services.history_service import record_undo

_DDL_LOCK = threading.Lock()
_TEAMKITS_BACKFILLED: set[tuple[str, str]] = set()

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
KIT_TYPES = ("home", "away", "gk", "third")
KIT_NUM_TO_TYPE: dict[int, str] = {0: "home", 1: "away", 2: "gk", 3: "third"}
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


def _safe_pos_int(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        parsed = int(str(val).strip())
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _to_byte(val: Any, default: int = 0) -> int:
    try:
        parsed = int(str(val).strip())
    except (TypeError, ValueError):
        return default
    return max(0, min(255, parsed))


def _rgb_hex(r: Any, g: Any, b: Any, fallback: str) -> str:
    if r is None or g is None or b is None:
        return fallback
    try:
        ri = max(0, min(255, int(str(r).strip())))
        gi = max(0, min(255, int(str(g).strip())))
        bi = max(0, min(255, int(str(b).strip())))
    except (TypeError, ValueError):
        return fallback
    return f"#{ri:02x}{gi:02x}{bi:02x}"


def _team_color_from_raw(raw_obj: dict[str, Any], idx: int, fallback: str) -> str:
    explicit = raw_obj.get(f"color{idx}")
    if isinstance(explicit, str) and HEX_COLOR_RE.match(explicit.strip()):
        return explicit.strip().lower()
    return _rgb_hex(
        raw_obj.get(f"teamcolor{idx}r"),
        raw_obj.get(f"teamcolor{idx}g"),
        raw_obj.get(f"teamcolor{idx}b"),
        fallback,
    )


def ensure_club_tables(conn: sqlite3.Connection) -> None:
    """Cria tabelas auxiliares de ligas, kits e logos sem alterar o schema.sql base."""
    existing_tables = {
        r["name"]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN ('leagues', 'team_kits', 'team_assets')"
        ).fetchall()
    }
    if len(existing_tables) < 3:
        with _DDL_LOCK:
            created = False
            if "leagues" not in existing_tables:
                conn.execute(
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
                    )
                    """
                )
                created = True

            if "team_kits" not in existing_tables:
                conn.execute(
                    """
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
                    )
                    """
                )
                created = True

            if "team_assets" not in existing_tables:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS team_assets (
                        teamid     INTEGER PRIMARY KEY,
                        logo_path  TEXT,
                        updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                        FOREIGN KEY (teamid) REFERENCES teams(teamid) ON DELETE CASCADE
                    )
                    """
                )
                created = True

            if created:
                conn.commit()

    # Sincroniza ligas já referenciadas em `teams` caso ainda não estejam em `leagues`
    missing_rows = conn.execute(
        """
        SELECT DISTINCT t.leagueid
        FROM teams t
        WHERE t.leagueid IS NOT NULL
          AND t.leagueid != ''
          AND NOT EXISTS (SELECT 1 FROM leagues l WHERE l.leagueid = t.leagueid)
        ORDER BY t.leagueid ASC
        """
    ).fetchall()

    if missing_rows:
        existing_nations = {
            int(r["nationid"]) for r in conn.execute("SELECT nationid FROM nations").fetchall()
        }
        inserted = False
        for r in missing_rows:
            lid = _safe_pos_int(r["leagueid"])
            if lid is None:
                continue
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
            inserted = True
        if inserted:
            conn.commit()


def _backfill_leagues_from_source(conn: sqlite3.Connection) -> None:
    """Para projetos criados antes da importação de ligas/leagueteamlinks, lê em modo somente leitura."""
    try:
        league_count = int(conn.execute("SELECT COUNT(*) FROM leagues").fetchone()[0])
        linked_teams = int(
            conn.execute(
                "SELECT COUNT(*) FROM teams WHERE typeof(leagueid) = 'integer' AND leagueid > 0"
            ).fetchone()[0]
        )
        if league_count > 0 and linked_teams > 0:
            return

        meta = conn.execute("SELECT source_db_path, source_meta_xml FROM project_meta WHERE id = 1").fetchone()
        if meta is None:
            return
        db_path = Path(str(meta["source_db_path"] or ""))
        meta_path = Path(str(meta["source_meta_xml"] or ""))
        if not db_path.is_file() or not meta_path.is_file():
            return

        from backend.app.services.t3db_bridge import T3DBError, read_table

        existing_nations = {
            int(r["nationid"]) for r in conn.execute("SELECT nationid FROM nations").fetchall()
        }
        changed = False

        if league_count == 0:
            try:
                lg_rows = read_table(db_path, meta_path, "leagues").get("rows", [])
            except T3DBError:
                lg_rows = []
            for lg in lg_rows:
                lid = _safe_pos_int(lg.get("leagueid"))
                if lid is None:
                    continue
                cid = _safe_pos_int(lg.get("countryid") or lg.get("nationid"))
                safe_nat = cid if (cid in existing_nations) else None
                lvl = _safe_pos_int(lg.get("level")) or 1
                known = KNOWN_FIFA14_LEAGUES.get(lid)
                lg_name = str(lg.get("leaguename") or (known[0] if known else f"Liga {lid}"))
                lg_abbr = lg.get("leagueabbr") or (known[1] if known else None)
                conn.execute(
                    """
                    INSERT OR IGNORE INTO leagues (leagueid, leaguename, leagueabbr, nationid, level)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (lid, lg_name, lg_abbr, safe_nat, max(1, min(10, lvl))),
                )
                changed = True

        if linked_teams == 0:
            try:
                ltl_rows = read_table(db_path, meta_path, "leagueteamlinks").get("rows", [])
            except T3DBError:
                ltl_rows = []
            for ltl in ltl_rows:
                tid = _safe_pos_int(ltl.get("teamid"))
                lid = _safe_pos_int(ltl.get("leagueid"))
                if tid is None or lid is None:
                    continue
                known = KNOWN_FIFA14_LEAGUES.get(lid)
                if known:
                    name, abbr, nationid = known
                    safe_nat = nationid if (nationid in existing_nations) else None
                else:
                    name, abbr, safe_nat = f"Liga {lid}", f"L{lid}", None
                conn.execute(
                    """
                    INSERT OR IGNORE INTO leagues (leagueid, leaguename, leagueabbr, nationid, level)
                    VALUES (?, ?, ?, ?, 1)
                    """,
                    (lid, name, abbr, safe_nat),
                )
                conn.execute(
                    "UPDATE teams SET leagueid = ? WHERE teamid = ? AND (leagueid IS NULL OR leagueid = '' OR leagueid = 0)",
                    (lid, tid),
                )
                changed = True

        if changed:
            conn.commit()
    except Exception:
        # Backfill é melhor-esforço; nunca deve quebrar a listagem de ligas
        return


def import_teamkits_rows(
    conn: sqlite3.Connection,
    rows: list[dict[str, Any]],
    commit: bool = False,
) -> int:
    """Importa linhas da tabela `teamkits` do FIFA 14 para `team_kits` preservando edições existentes."""
    ensure_club_tables(conn)
    if not rows:
        return 0
    existing_teams = {
        int(r["teamid"]) for r in conn.execute("SELECT teamid FROM teams").fetchall()
    }
    if not existing_teams:
        return 0

    inserted = 0
    for row in rows:
        tid = _safe_pos_int(row.get("teamtechid") if row.get("teamtechid") is not None else row.get("teamid"))
        if tid is None or tid not in existing_teams:
            continue

        raw_ktype = row.get("teamkittypeid") if row.get("teamkittypeid") is not None else row.get("kittype")
        if raw_ktype is None:
            continue
        try:
            knum = int(str(raw_ktype).strip())
        except (TypeError, ValueError):
            continue
        kit_type = KIT_NUM_TO_TYPE.get(knum)
        if kit_type is None:
            continue

        defaults = DEFAULT_KIT_CONFIGS[kit_type]
        color1 = _rgb_hex(
            row.get("teamcolorprimr"),
            row.get("teamcolorprimg"),
            row.get("teamcolorprimb"),
            defaults["color1"],
        )
        color2 = _rgb_hex(
            row.get("teamcolorsecr"),
            row.get("teamcolorsecg"),
            row.get("teamcolorsecb"),
            defaults["color2"],
        )
        color3 = _rgb_hex(
            row.get("teamcolortertr"),
            row.get("teamcolortertg"),
            row.get("teamcolortertb"),
            defaults["color3"],
        )
        number_color = _rgb_hex(
            row.get("numbercolorr") if row.get("numbercolorr") is not None else row.get("jerseynumbercolorr"),
            row.get("numbercolorg") if row.get("numbercolorg") is not None else row.get("jerseynumbercolorg"),
            row.get("numbercolorb") if row.get("numbercolorb") is not None else row.get("jerseynumbercolorb"),
            defaults["number_color"],
        )
        name_color = _rgb_hex(
            row.get("jerseynamecolorr") if row.get("jerseynamecolorr") is not None else row.get("namecolorr"),
            row.get("jerseynamecolorg") if row.get("jerseynamecolorg") is not None else row.get("namecolorg"),
            row.get("jerseynamecolorb") if row.get("jerseynamecolorb") is not None else row.get("namecolorb"),
            defaults["name_color"],
        )
        collar_raw = row.get("jerseycollargeometrytype")
        collar_type = max(0, min(10, _to_byte(collar_raw, defaults["collar_type"]))) if collar_raw is not None else defaults["collar_type"]

        cur = conn.execute(
            """
            INSERT OR IGNORE INTO team_kits
                (teamid, kit_type, color1, color2, color3, collar_type, pattern, number_color, name_color, is_modified)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                tid,
                kit_type,
                color1,
                color2,
                color3,
                collar_type,
                defaults["pattern"],
                number_color,
                name_color,
            ),
        )
        if cur.rowcount and cur.rowcount > 0:
            inserted += 1

    if commit and inserted > 0:
        conn.commit()
    return inserted


def _backfill_teamkits_from_source(conn: sqlite3.Connection) -> None:
    """Para projetos já existentes, importa cores e golas de `teamkits` do banco original em modo somente leitura."""
    try:
        if conn.execute("SELECT 1 FROM team_kits WHERE is_modified = 0 LIMIT 1").fetchone() is not None:
            return
        meta = conn.execute(
            "SELECT source_db_path, source_meta_xml FROM project_meta WHERE id = 1"
        ).fetchone()
        if meta is None:
            return
        db_str = str(meta["source_db_path"] or "")
        meta_str = str(meta["source_meta_xml"] or "")
        if not db_str or not meta_str:
            return
        db_list = conn.execute("PRAGMA database_list").fetchone()
        sqlite_file = str(db_list["file"] if db_list else "")
        cache_key = (sqlite_file, db_str)
        if cache_key in _TEAMKITS_BACKFILLED:
            return
        _TEAMKITS_BACKFILLED.add(cache_key)

        db_path = Path(db_str)
        meta_path = Path(meta_str)
        if not db_path.is_file() or not meta_path.is_file():
            return

        from backend.app.services.t3db_bridge import T3DBError, read_table

        try:
            kit_rows = read_table(db_path, meta_path, "teamkits").get("rows", [])
        except T3DBError:
            kit_rows = []
        if kit_rows:
            import_teamkits_rows(conn, kit_rows, commit=True)
    except Exception:
        return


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


def _parse_json_obj(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, json.JSONDecodeError):
        return {}


def _league_meta_from_raw(
    conn: sqlite3.Connection,
    raw_obj: dict[str, Any],
    leagueid: int,
    leaguename: str,
    project_id: str | None,
) -> dict[str, Any]:
    logo_main = raw_obj.get("logo_256_file")
    logo_banner = raw_obj.get("logo_banner_file")
    logo_v = str(raw_obj.get("logo_updated_at") or "1")
    has_custom_main = bool(logo_main)
    has_custom_banner = bool(logo_banner)
    has_game_main = False if has_custom_main else has_league_logo(conn, leagueid, "main", project_id=project_id)
    has_game_banner = False if has_custom_banner else has_league_logo(conn, leagueid, "banner", project_id=project_id)
    has_logo_main = bool(has_custom_main or has_game_main)
    has_logo_banner = bool(has_custom_banner or has_game_banner)
    return {
        "display_name": str(raw_obj.get("display_name") or leaguename),
        "long_name": str(raw_obj.get("long_name") or leaguename),
        "use_default_3d_logo": bool(raw_obj.get("use_default_3d_logo", False)),
        "obj_win_promo": int(raw_obj.get("obj_win_promo", 2) or 2),
        "obj_champions": int(raw_obj.get("obj_champions", 5) or 5),
        "obj_europa": int(raw_obj.get("obj_europa", 9) or 9),
        "obj_medium": int(raw_obj.get("obj_medium", 13) or 13),
        "obj_relegation": int(raw_obj.get("obj_relegation", 15) or 15),
        "has_logo_main": has_logo_main,
        "has_custom_logo_main": has_custom_main,
        "logo_main_url": (
            f"/api/projects/{project_id}/leagues/{leagueid}/logo/main?v={logo_v if has_custom_main else 'game'}"
            if (has_logo_main and project_id)
            else None
        ),
        "has_logo_banner": has_logo_banner,
        "has_custom_logo_banner": has_custom_banner,
        "logo_banner_url": (
            f"/api/projects/{project_id}/leagues/{leagueid}/logo/banner?v={logo_v if has_custom_banner else 'game'}"
            if (has_logo_banner and project_id)
            else None
        ),
    }


def list_leagues(conn: sqlite3.Connection, search: str = "", project_id: str | None = None) -> list[dict[str, Any]]:
    ensure_club_tables(conn)
    if not search.strip():
        _backfill_leagues_from_source(conn)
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
            l.raw_json,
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

    result: list[dict[str, Any]] = []
    for r in rows:
        lid = int(r["leagueid"])
        lg_name = r["leaguename"] or f"Liga {lid}"
        raw_obj = _parse_json_obj(r["raw_json"])
        result.append(
            {
                "leagueid": lid,
                "leaguename": lg_name,
                "leagueabbr": r["leagueabbr"] or "",
                "nationid": int(r["nationid"]) if r["nationid"] is not None else None,
                "nation_name": r["nation_name"] or "Internacional",
                "level": int(r["level"] or 1),
                "is_custom": bool(r["is_custom"]),
                "is_modified": bool(r["is_modified"]),
                "club_count": int(r["club_count"] or 0),
                **_league_meta_from_raw(conn, raw_obj, lid, lg_name, project_id),
            }
        )
    return result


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
    record_undo(
        conn,
        "league_create",
        "league",
        leagueid,
        f"Liga '{name}' criada (ID {leagueid})",
        {"leagueid": leagueid},
    )
    _audit(conn, "criacao_liga", "league", leagueid, f"Liga '{name}' criada (ID {leagueid}).", payload)
    conn.commit()
    return [l for l in list_leagues(conn) if l["leagueid"] == leagueid][0]


def update_league(
    conn: sqlite3.Connection,
    leagueid: int,
    payload: dict[str, Any],
    project_id: str | None = None,
) -> dict[str, Any]:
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

    raw_obj = _parse_json_obj(existing["raw_json"])
    raw_changed = False
    for text_key in ("display_name", "long_name"):
        if text_key in payload:
            raw_obj[text_key] = str(payload[text_key] or "").strip()[:100]
            raw_changed = True
    if "use_default_3d_logo" in payload:
        raw_obj["use_default_3d_logo"] = bool(payload["use_default_3d_logo"])
        raw_changed = True
    for obj_key in ("obj_win_promo", "obj_champions", "obj_europa", "obj_medium", "obj_relegation"):
        if obj_key in payload:
            raw_obj[obj_key] = _valid_int(payload[obj_key], obj_key, 1, 40)
            raw_changed = True

    if raw_changed:
        updates["raw_json"] = json.dumps(raw_obj, ensure_ascii=False)

    if not updates:
        raise ClubServiceError("body", "Nenhum campo válido enviado para atualização da liga.")

    before_lg = dict(existing)
    set_sql = ", ".join(f"{k} = ?" for k in updates) + ", is_modified = 1"
    conn.execute(f"UPDATE leagues SET {set_sql} WHERE leagueid = ?", [*updates.values(), leagueid])
    record_undo(
        conn,
        "league_update",
        "league",
        leagueid,
        f"Liga '{before_lg['leaguename']}' editada (ID {leagueid})",
        {"leagueid": leagueid, "before": {k: before_lg[k] for k in (*updates.keys(), "is_modified")}},
    )
    _audit(conn, "edicao_liga", "league", leagueid, f"Liga {leagueid} atualizada.", payload)
    conn.commit()
    return [l for l in list_leagues(conn, project_id=project_id) if l["leagueid"] == leagueid][0]


def swap_league_ids(conn: sqlite3.Connection, league_id_a: int, league_id_b: int) -> dict[str, Any]:
    ensure_club_tables(conn)
    if league_id_a == league_id_b:
        raise ClubServiceError("leagueid", "Escolha duas ligas diferentes para trocar os IDs.")
    row_a = conn.execute("SELECT * FROM leagues WHERE leagueid = ?", (league_id_a,)).fetchone()
    row_b = conn.execute("SELECT * FROM leagues WHERE leagueid = ?", (league_id_b,)).fetchone()
    if row_a is None or row_b is None:
        raise ClubServiceError("leagueid", "Uma das ligas selecionadas não foi encontrada.", 404)

    temp_id = -999991
    while conn.execute("SELECT 1 FROM leagues WHERE leagueid = ?", (temp_id,)).fetchone():
        temp_id -= 1

    # Preserva se cada ID já existia no fifa_ng_db.db (is_custom / patched_to_db)
    raw_a = _parse_json_obj(row_a["raw_json"])
    raw_b = _parse_json_obj(row_b["raw_json"])
    slot_a_custom = int(row_a["is_custom"])
    slot_b_custom = int(row_b["is_custom"])
    slot_a_patched = bool(raw_a.get("patched_to_db"))
    slot_b_patched = bool(raw_b.get("patched_to_db"))

    # Atualiza `is_custom` e flag `patched_to_db` de acordo com o ID de destino de cada linha
    new_raw_for_b_slot = dict(raw_a)
    if slot_b_patched:
        new_raw_for_b_slot["patched_to_db"] = True
    else:
        new_raw_for_b_slot.pop("patched_to_db", None)

    new_raw_for_a_slot = dict(raw_b)
    if slot_a_patched:
        new_raw_for_a_slot["patched_to_db"] = True
    else:
        new_raw_for_a_slot.pop("patched_to_db", None)

    swapped_teams = conn.execute(
        "SELECT teamid, raw_json FROM teams WHERE leagueid IN (?, ?)",
        (league_id_a, league_id_b),
    ).fetchall()
    for tr in swapped_teams:
        traw = _parse_json_obj(tr["raw_json"])
        traw["is_modified"] = True
        conn.execute(
            "UPDATE teams SET raw_json = ? WHERE teamid = ?",
            (json.dumps(traw, ensure_ascii=False), int(tr["teamid"])),
        )

    conn.execute("UPDATE teams SET leagueid = ? WHERE leagueid = ?", (temp_id, league_id_a))
    conn.execute("UPDATE teams SET leagueid = ? WHERE leagueid = ?", (league_id_a, league_id_b))
    conn.execute("UPDATE teams SET leagueid = ? WHERE leagueid = ?", (league_id_b, temp_id))

    conn.execute("UPDATE leagues SET leagueid = ?, is_modified = 1 WHERE leagueid = ?", (temp_id, league_id_a))
    conn.execute(
        "UPDATE leagues SET leagueid = ?, is_custom = ?, is_modified = 1, raw_json = ? WHERE leagueid = ?",
        (league_id_a, slot_a_custom, json.dumps(new_raw_for_a_slot, ensure_ascii=False), league_id_b),
    )
    conn.execute(
        "UPDATE leagues SET leagueid = ?, is_custom = ?, is_modified = 1, raw_json = ? WHERE leagueid = ?",
        (league_id_b, slot_b_custom, json.dumps(new_raw_for_b_slot, ensure_ascii=False), temp_id),
    )

    _audit(
        conn,
        "troca_id_liga",
        "league",
        league_id_a,
        f"IDs trocados entre '{row_a['leaguename']}' ({league_id_a}) e '{row_b['leaguename']}' ({league_id_b}).",
        {"a": league_id_a, "b": league_id_b},
    )
    conn.commit()
    return {"swapped": True, "a": league_id_a, "b": league_id_b}


def tune_league_overall(conn: sqlite3.Connection, leagueid: int, delta: int) -> dict[str, Any]:
    ensure_club_tables(conn)
    if delta not in (-1, 1):
        raise ClubServiceError("delta", "Use +1 ou -1 para ajustar o Overall da liga.")
    existing = conn.execute("SELECT * FROM leagues WHERE leagueid = ?", (leagueid,)).fetchone()
    if existing is None:
        raise ClubServiceError("leagueid", f"Liga {leagueid} não encontrada.", 404)

    rows = conn.execute(
        """
        SELECT DISTINCT p.playerid, p.overallrating
        FROM players p
        JOIN teamplayerlinks tpl ON tpl.playerid = p.playerid
        JOIN teams t ON t.teamid = tpl.teamid
        WHERE t.leagueid = ?
        """,
        (leagueid,),
    ).fetchall()

    updated = 0
    for r in rows:
        old_ovr = int(r["overallrating"])
        new_ovr = max(1, min(99, old_ovr + delta))
        if new_ovr != old_ovr:
            conn.execute(
                "UPDATE players SET overallrating = ?, is_modified = 1 WHERE playerid = ?",
                (new_ovr, int(r["playerid"])),
            )
            updated += 1

    _audit(
        conn,
        "ajuste_overall_liga",
        "league",
        leagueid,
        f"Overall dos jogadores da liga '{existing['leaguename']}' ajustado em {delta:+d} ({updated} atleta(s)).",
        {"delta": delta, "updated": updated},
    )
    conn.commit()
    return {"leagueid": leagueid, "delta": delta, "updated": updated}


def set_league_logo(
    conn: sqlite3.Connection, project_id: str, leagueid: int, slot: str, filename: str
) -> dict[str, Any]:
    ensure_club_tables(conn)
    existing = conn.execute("SELECT * FROM leagues WHERE leagueid = ?", (leagueid,)).fetchone()
    if existing is None:
        raise ClubServiceError("leagueid", f"Liga {leagueid} não encontrada.", 404)
    raw_obj = _parse_json_obj(existing["raw_json"])
    key = "logo_256_file" if slot == "main" else "logo_banner_file"
    import time as _time

    stamp = int(_time.time())
    raw_obj[key] = filename
    raw_obj["logo_updated_at"] = stamp
    conn.execute(
        "UPDATE leagues SET raw_json = ? WHERE leagueid = ?",
        (json.dumps(raw_obj, ensure_ascii=False), leagueid),
    )
    _audit(conn, "upload_logo_liga", "league", leagueid, f"Logo ({slot}) da liga {leagueid} atualizado.", {"arquivo": filename})
    conn.commit()
    return {
        "slot": slot,
        "has_logo": True,
        "logo_url": f"/api/projects/{project_id}/leagues/{leagueid}/logo/{slot}?v={stamp}",
    }


def clear_league_logo(conn: sqlite3.Connection, leagueid: int, slot: str) -> str | None:
    ensure_club_tables(conn)
    existing = conn.execute("SELECT * FROM leagues WHERE leagueid = ?", (leagueid,)).fetchone()
    if existing is None:
        return None
    raw_obj = _parse_json_obj(existing["raw_json"])
    key = "logo_256_file" if slot == "main" else "logo_banner_file"
    old = raw_obj.pop(key, None)
    conn.execute(
        "UPDATE leagues SET raw_json = ? WHERE leagueid = ?",
        (json.dumps(raw_obj, ensure_ascii=False), leagueid),
    )
    _audit(conn, "remocao_logo_liga", "league", leagueid, f"Logo ({slot}) da liga {leagueid} removido.")
    conn.commit()
    return old


def delete_league(conn: sqlite3.Connection, leagueid: int) -> dict[str, Any]:
    ensure_club_tables(conn)
    existing = conn.execute("SELECT * FROM leagues WHERE leagueid = ?", (leagueid,)).fetchone()
    if existing is None:
        raise ClubServiceError("leagueid", f"Liga {leagueid} não encontrada.", 404)

    club_rows = conn.execute(
        "SELECT teamid, raw_json FROM teams WHERE leagueid = ?", (leagueid,)
    ).fetchall()
    club_ids = [int(r["teamid"]) for r in club_rows]
    detached = len(club_ids)
    for cr in club_rows:
        traw = _parse_json_obj(cr["raw_json"])
        traw["is_modified"] = True
        conn.execute(
            "UPDATE teams SET leagueid = NULL, raw_json = ? WHERE teamid = ?",
            (json.dumps(traw, ensure_ascii=False), int(cr["teamid"])),
        )
    conn.execute("DELETE FROM leagues WHERE leagueid = ?", (leagueid,))
    record_undo(
        conn,
        "league_delete",
        "league",
        leagueid,
        f"Liga '{existing['leaguename']}' removida",
        {"league": dict(existing), "club_ids": club_ids},
    )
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


def _serialize_kits(
    conn: sqlite3.Connection,
    teamid: int,
    project_id: str,
    assetid: int | None = None,
) -> list[dict[str, Any]]:
    if assetid is None:
        trow = conn.execute("SELECT assetid FROM teams WHERE teamid = ?", (teamid,)).fetchone()
        assetid = int(trow["assetid"]) if (trow and trow["assetid"] is not None) else teamid

    rows = conn.execute(
        "SELECT * FROM team_kits WHERE teamid = ?",
        (teamid,),
    ).fetchall()
    by_type = {r["kit_type"]: r for r in rows}

    result: list[dict[str, Any]] = []
    for ktype in KIT_TYPES:
        r = by_type.get(ktype)
        defaults = DEFAULT_KIT_CONFIGS[ktype]
        game_info = get_kit_texture_info(conn, project_id, teamid, ktype, assetid=assetid)
        game_fields = {
            "has_game_kit": game_info["has_game_kit"],
            "game_frame_count": game_info["frame_count"],
            "game_frames": game_info["frames"],
            "game_image_base_url": (
                f"/api/projects/{project_id}/clubs/{teamid}/kits/{ktype}/image?source=game"
                if game_info["has_game_kit"]
                else None
            ),
        }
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
                    **game_fields,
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
                    **game_fields,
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
        tid = int(r["teamid"])
        asset_id = int(r["assetid"]) if r["assetid"] is not None else tid
        has_custom_logo = bool(r["logo_path"])
        has_game_logo = False if has_custom_logo else has_club_crest(conn, tid, asset_id, project_id=project_id)
        has_logo = bool(has_custom_logo or has_game_logo)
        items.append(
            {
                "teamid": tid,
                "teamname": r["teamname"],
                "teamnameabbr": r["teamnameabbr"] or "",
                "leagueid": int(r["leagueid"]) if r["leagueid"] is not None else None,
                "league_name": r["league_name"] or "Sem liga",
                "nationid": int(r["nationid"]) if r["nationid"] is not None else None,
                "nation_name": r["nation_name"] or "—",
                "assetid": asset_id,
                "homestadium": int(r["homestadium"]) if r["homestadium"] is not None else None,
                "transferbudget": int(r["transferbudget"]),
                "domesticprestige": int(r["domesticprestige"]),
                "internationalprestige": int(r["internationalprestige"]),
                "player_count": int(r["player_count"]),
                "is_custom": bool(raw_obj.get("is_custom")),
                "is_modified": bool(raw_obj.get("is_modified")),
                "has_logo": has_logo,
                "has_custom_logo": has_custom_logo,
                "logo_url": (
                    f"/api/projects/{project_id}/clubs/{tid}/logo?v={r['logo_updated_at'] if has_custom_logo else 'game'}"
                    if has_logo
                    else None
                ),
            }
        )

    return {"total": int(total), "page": page, "page_size": page_size, "items": items}


def get_club_detail(conn: sqlite3.Connection, project_id: str, teamid: int) -> dict[str, Any]:
    ensure_club_tables(conn)
    _backfill_teamkits_from_source(conn)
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
        LIMIT 120
        """,
        (teamid,),
    ).fetchall()

    raw_obj = _parse_json_obj(r["raw_json"])
    default_traits = {
        "impatient_board": False,
        "loyal_board": False,
        "squad_rotation": False,
        "consistent_lineup": False,
        "defend_lead": False,
        "keep_up_pressure": False,
        "switch_wingers": False,
        "center_backs_split": False,
        "more_attacking_home": False,
        "short_out_back": False,
    }
    raw_traits = raw_obj.get("traits") if isinstance(raw_obj.get("traits"), dict) else {}
    merged_traits = {k: bool(raw_traits.get(k, default_traits[k])) for k in default_traits}

    asset_v = str(raw_obj.get("asset_updated_at") or "1")
    adboard_file = raw_obj.get("adboard_file")
    flag_file = raw_obj.get("flag_file")
    asset_id = int(r["assetid"]) if r["assetid"] is not None else int(r["teamid"])
    has_custom_logo = bool(r["logo_path"])
    has_game_logo = False if has_custom_logo else has_club_crest(conn, teamid, asset_id, project_id=project_id)
    has_logo = bool(has_custom_logo or has_game_logo)
    return {
        "teamid": int(r["teamid"]),
        "teamname": r["teamname"],
        "teamnameabbr": r["teamnameabbr"] or "",
        "leagueid": int(r["leagueid"]) if r["leagueid"] is not None else None,
        "league_name": r["league_name"] or "Sem liga",
        "nationid": int(r["nationid"]) if r["nationid"] is not None else None,
        "nation_name": r["nation_name"] or "—",
        "assetid": asset_id,
        "homestadium": int(r["homestadium"]) if r["homestadium"] is not None else None,
        "transferbudget": int(r["transferbudget"]),
        "domesticprestige": int(r["domesticprestige"]),
        "internationalprestige": int(r["internationalprestige"]),
        "is_custom": bool(raw_obj.get("is_custom")),
        "is_modified": bool(raw_obj.get("is_modified")),
        "has_logo": has_logo,
        "has_custom_logo": has_custom_logo,
        "logo_url": (
            f"/api/projects/{project_id}/clubs/{teamid}/logo?v={r['logo_updated_at'] if has_custom_logo else 'game'}"
            if has_logo
            else None
        ),
        "display_name": str(raw_obj.get("display_name") or r["teamname"]),
        "short_name": str(raw_obj.get("short_name") or r["teamnameabbr"] or r["teamname"]),
        "full_name": str(raw_obj.get("full_name") or r["teamname"]),
        "stadium_name": str(raw_obj.get("stadium_name") or ""),
        "manager_firstname": str(raw_obj.get("manager_firstname") or ""),
        "manager_lastname": str(raw_obj.get("manager_lastname") or ""),
        "color1": _team_color_from_raw(raw_obj, 1, "#b91c1c"),
        "color2": _team_color_from_raw(raw_obj, 2, "#ffffff"),
        "color3": _team_color_from_raw(raw_obj, 3, "#1e293b"),
        "objective": str(raw_obj.get("objective") or "mid_table"),
        "highest_expected": str(raw_obj.get("highest_expected") or "europa"),
        "probable": str(raw_obj.get("probable") or "mid_table"),
        "rivalteam": int(raw_obj["rivalteam"]) if raw_obj.get("rivalteam") else None,
        "balltype": int(raw_obj.get("balltype", 0) or 0),
        "last_year_league": int(raw_obj["last_year_league"]) if raw_obj.get("last_year_league") else (int(r["leagueid"]) if r["leagueid"] is not None else None),
        "last_year_pos": int(raw_obj.get("last_year_pos", 10) or 10),
        "last_year_champion": bool(raw_obj.get("last_year_champion", False)),
        "traits": merged_traits,
        "has_adboard": bool(adboard_file),
        "adboard_url": (
            f"/api/projects/{project_id}/clubs/{teamid}/asset/adboard?v={asset_v}"
            if adboard_file
            else None
        ),
        "has_flag": bool(flag_file),
        "flag_url": (
            f"/api/projects/{project_id}/clubs/{teamid}/asset/flag?v={asset_v}"
            if flag_file
            else None
        ),
        "kits": _serialize_kits(conn, teamid, project_id, assetid=asset_id),
        "squad": [
            {
                "playerid": int(sr["playerid"]),
                "nome_completo": (sr["display_name"] or "").strip() or f"Jogador {sr['playerid']}",
                "overallrating": int(sr["overallrating"]),
                "posicao": int(sr["preferredposition1"]),
                "squad_position": int(sr["position"]),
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

    record_undo(
        conn,
        "club_create",
        "team",
        teamid,
        f"Clube '{name}' criado (ID {teamid})",
        {"teamid": teamid},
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

    if "homestadium" in payload:
        hs = payload["homestadium"]
        updates["homestadium"] = None if hs in (None, "") else _valid_int(hs, "homestadium", 0, 99999)

    raw_obj = _parse_json_obj(existing["raw_json"])
    raw_changed = False
    for text_key in (
        "display_name",
        "short_name",
        "full_name",
        "stadium_name",
        "manager_firstname",
        "manager_lastname",
        "objective",
        "highest_expected",
        "probable",
    ):
        if text_key in payload:
            raw_obj[text_key] = str(payload[text_key] or "").strip()[:100]
            raw_changed = True
    for ckey in ("color1", "color2", "color3"):
        if ckey in payload:
            raw_obj[ckey] = _valid_hex(payload[ckey], ckey)
            raw_changed = True
    if "rivalteam" in payload:
        rt = payload["rivalteam"]
        raw_obj["rivalteam"] = None if rt in (None, "", 0) else _valid_int(rt, "rivalteam", 1, 999999)
        raw_changed = True
    if "balltype" in payload:
        raw_obj["balltype"] = _valid_int(payload["balltype"], "balltype", 0, 999)
        raw_changed = True
    if "last_year_league" in payload:
        lyl = payload["last_year_league"]
        raw_obj["last_year_league"] = None if lyl in (None, "", 0) else _valid_int(lyl, "last_year_league", 1, 99999)
        raw_changed = True
    if "last_year_pos" in payload:
        raw_obj["last_year_pos"] = _valid_int(payload["last_year_pos"], "last_year_pos", 1, 40)
        raw_changed = True
    if "last_year_champion" in payload:
        raw_obj["last_year_champion"] = bool(payload["last_year_champion"])
        raw_changed = True
    if "traits" in payload and isinstance(payload["traits"], dict):
        cur_traits = raw_obj.get("traits") if isinstance(raw_obj.get("traits"), dict) else {}
        for k, v in payload["traits"].items():
            cur_traits[str(k)] = bool(v)
        raw_obj["traits"] = cur_traits
        raw_changed = True

    if not updates and not raw_changed:
        raise ClubServiceError("body", "Nenhum campo válido enviado para atualização do clube.")

    raw_obj["is_modified"] = True
    updates["raw_json"] = json.dumps(raw_obj, ensure_ascii=False)

    before_team = {k: dict(existing)[k] for k in updates.keys()}
    set_sql = ", ".join(f"{k} = ?" for k in updates)
    conn.execute(f"UPDATE teams SET {set_sql} WHERE teamid = ?", [*updates.values(), teamid])
    record_undo(
        conn,
        "club_update",
        "team",
        teamid,
        f"Clube '{existing['teamname']}' editado (ID {teamid})",
        {"teamid": teamid, "before": before_team},
    )
    _audit(conn, "edicao_clube", "team", teamid, f"Clube {teamid} atualizado.", payload)
    conn.commit()
    return get_club_detail(conn, project_id, teamid)


def set_club_extra_asset(
    conn: sqlite3.Connection, project_id: str, teamid: int, slot: str, filename: str
) -> dict[str, Any]:
    ensure_club_tables(conn)
    existing = conn.execute("SELECT * FROM teams WHERE teamid = ?", (teamid,)).fetchone()
    if existing is None:
        raise ClubServiceError("teamid", f"Clube {teamid} não encontrado.", 404)
    import time as _time

    raw_obj = _parse_json_obj(existing["raw_json"])
    stamp = int(_time.time())
    key = "adboard_file" if slot == "adboard" else "flag_file"
    raw_obj[key] = filename
    raw_obj["asset_updated_at"] = stamp
    raw_obj["is_modified"] = True
    conn.execute("UPDATE teams SET raw_json = ? WHERE teamid = ?", (json.dumps(raw_obj, ensure_ascii=False), teamid))
    _audit(conn, "upload_asset_clube", "team", teamid, f"Asset ({slot}) do clube {teamid} atualizado.", {"arquivo": filename})
    conn.commit()
    return {
        "slot": slot,
        "has_asset": True,
        "url": f"/api/projects/{project_id}/clubs/{teamid}/asset/{slot}?v={stamp}",
    }


def clear_club_extra_asset(conn: sqlite3.Connection, teamid: int, slot: str) -> str | None:
    ensure_club_tables(conn)
    existing = conn.execute("SELECT * FROM teams WHERE teamid = ?", (teamid,)).fetchone()
    if existing is None:
        return None
    raw_obj = _parse_json_obj(existing["raw_json"])
    key = "adboard_file" if slot == "adboard" else "flag_file"
    old = raw_obj.pop(key, None)
    conn.execute("UPDATE teams SET raw_json = ? WHERE teamid = ?", (json.dumps(raw_obj, ensure_ascii=False), teamid))
    _audit(conn, "remocao_asset_clube", "team", teamid, f"Asset ({slot}) do clube {teamid} removido.")
    conn.commit()
    return old


def delete_club(conn: sqlite3.Connection, teamid: int) -> dict[str, Any]:
    ensure_club_tables(conn)
    existing = conn.execute("SELECT * FROM teams WHERE teamid = ?", (teamid,)).fetchone()
    if existing is None:
        raise ClubServiceError("teamid", f"Clube {teamid} não encontrado.", 404)

    links_snapshot = [
        dict(lr)
        for lr in conn.execute("SELECT * FROM teamplayerlinks WHERE teamid = ?", (teamid,)).fetchall()
    ]
    linked_players = len(links_snapshot)
    kits_snapshot = [
        dict(kr)
        for kr in conn.execute("SELECT * FROM team_kits WHERE teamid = ?", (teamid,)).fetchall()
    ]

    logo_row = conn.execute("SELECT logo_path FROM team_assets WHERE teamid = ?", (teamid,)).fetchone()
    kit_rows = conn.execute(
        "SELECT image_path FROM team_kits WHERE teamid = ? AND image_path IS NOT NULL", (teamid,)
    ).fetchall()

    # ON DELETE CASCADE limpa teamplayerlinks, team_kits e team_assets (jogadores continuam salvos)
    conn.execute("DELETE FROM teams WHERE teamid = ?", (teamid,))
    record_undo(
        conn,
        "club_delete",
        "team",
        teamid,
        f"Clube '{existing['teamname']}' removido",
        {"team": dict(existing), "links": links_snapshot, "kits": kits_snapshot},
    )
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
    record_undo(
        conn,
        "kit_update",
        "team_kit",
        teamid,
        f"Uniforme '{kit_type}' do clube {teamid} editado",
        {"teamid": teamid, "kit_type": kit_type, "before": dict(current) if current else None},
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
