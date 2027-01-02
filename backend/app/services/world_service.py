"""Serviço SQLite para Estádios, Treinadores e Formações/Táticas do FIFA 14.

Cria tabelas auxiliares (`stadiums`, `managers`, `formations`) de forma preguiçosa
sem alterar `schema.sql`. Importa registros do `fifa_ng_db.db` via `t3db_bridge`
quando disponível e mantém `raw_json` + `is_modified` sincronizados para exportação
segura pelo Patcher.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from backend.app.services.t3db_bridge import T3DBError, read_table

_DDL_LOCK = threading.Lock()

TACTIC_FIELDS = (
    "buildupspeed",
    "builduppassing",
    "chancecreationpassing",
    "chancecreationcrossing",
    "chancecreationshooting",
    "defencepressure",
    "defenceaggression",
    "defenceteamwidth",
    "defencedefenderline",
)

# 4-4-2 clássico normalizado (x: 0=defesa, 1=ataque | y: 0=esquerda, 1=direita)
DEFAULT_442_POSITIONS: list[dict[str, Any]] = [
    {"slot": 0, "position": 0, "x": 0.06, "y": 0.50},
    {"slot": 1, "position": 3, "x": 0.24, "y": 0.16},
    {"slot": 2, "position": 5, "x": 0.22, "y": 0.39},
    {"slot": 3, "position": 5, "x": 0.22, "y": 0.61},
    {"slot": 4, "position": 7, "x": 0.24, "y": 0.84},
    {"slot": 5, "position": 16, "x": 0.50, "y": 0.16},
    {"slot": 6, "position": 14, "x": 0.48, "y": 0.39},
    {"slot": 7, "position": 14, "x": 0.48, "y": 0.61},
    {"slot": 8, "position": 12, "x": 0.50, "y": 0.84},
    {"slot": 9, "position": 25, "x": 0.78, "y": 0.37},
    {"slot": 10, "position": 25, "x": 0.78, "y": 0.63},
]


class WorldServiceError(RuntimeError):
    def __init__(self, campo: str, mensagem: str, status_code: int = 422) -> None:
        super().__init__(mensagem)
        self.campo = campo
        self.mensagem = mensagem
        self.status_code = status_code


def _parse_json(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def _to_int(val: Any, default: int = 0) -> int:
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return default


def _to_float(val: Any, default: float = 0.5) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def ensure_world_tables(conn: sqlite3.Connection) -> None:
    """Cria tabelas `stadiums`, `managers` e `formations` de forma preguiçosa."""
    existing = {
        r["name"]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN ('stadiums', 'managers', 'formations')"
        ).fetchall()
    }
    if len(existing) == 3:
        return
    with _DDL_LOCK:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS stadiums (
                stadiumid   INTEGER PRIMARY KEY,
                name        TEXT    NOT NULL,
                capacity    INTEGER NOT NULL DEFAULT 30000,
                nationid    INTEGER,
                yearbuilt   INTEGER NOT NULL DEFAULT 1990,
                is_custom   INTEGER NOT NULL DEFAULT 0 CHECK (is_custom IN (0, 1)),
                is_modified INTEGER NOT NULL DEFAULT 0 CHECK (is_modified IN (0, 1)),
                raw_json    TEXT    NOT NULL DEFAULT '{}'
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS managers (
                managerid    INTEGER PRIMARY KEY,
                firstname    TEXT    NOT NULL DEFAULT '',
                surname      TEXT    NOT NULL DEFAULT '',
                commonname   TEXT    NOT NULL DEFAULT '',
                nationality  INTEGER,
                teamid       INTEGER,
                headassetid  INTEGER NOT NULL DEFAULT 0,
                suitcode     INTEGER NOT NULL DEFAULT 0,
                skintypecode INTEGER NOT NULL DEFAULT 1,
                is_custom    INTEGER NOT NULL DEFAULT 0 CHECK (is_custom IN (0, 1)),
                is_modified  INTEGER NOT NULL DEFAULT 0 CHECK (is_modified IN (0, 1)),
                raw_json     TEXT    NOT NULL DEFAULT '{}'
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS formations (
                formationid            INTEGER PRIMARY KEY,
                formationname          TEXT    NOT NULL,
                teamid                 INTEGER,
                positions_json         TEXT    NOT NULL DEFAULT '[]',
                buildupspeed           INTEGER NOT NULL DEFAULT 50,
                builduppassing         INTEGER NOT NULL DEFAULT 50,
                chancecreationpassing  INTEGER NOT NULL DEFAULT 50,
                chancecreationcrossing INTEGER NOT NULL DEFAULT 50,
                chancecreationshooting INTEGER NOT NULL DEFAULT 50,
                defencepressure        INTEGER NOT NULL DEFAULT 50,
                defenceaggression      INTEGER NOT NULL DEFAULT 50,
                defenceteamwidth       INTEGER NOT NULL DEFAULT 50,
                defencedefenderline    INTEGER NOT NULL DEFAULT 50,
                is_custom              INTEGER NOT NULL DEFAULT 0 CHECK (is_custom IN (0, 1)),
                is_modified            INTEGER NOT NULL DEFAULT 0 CHECK (is_modified IN (0, 1)),
                raw_json               TEXT    NOT NULL DEFAULT '{}'
            )
            """
        )
        conn.commit()


def _extract_positions_from_raw(raw: dict[str, Any]) -> list[dict[str, Any]]:
    slots: list[dict[str, Any]] = []
    has_any = False
    for i in range(11):
        ox = raw.get(f"offset{i}x")
        oy = raw.get(f"offset{i}y")
        pos = raw.get(f"position{i}")
        if ox is not None or oy is not None or pos is not None:
            has_any = True
        d = DEFAULT_442_POSITIONS[i]
        x_val = max(0.03, min(0.97, _to_float(ox, d["x"])))
        y_val = max(0.04, min(0.96, _to_float(oy, d["y"])))
        slots.append(
            {
                "slot": i,
                "position": max(0, min(27, _to_int(pos, d["position"]))),
                "x": round(x_val, 3),
                "y": round(y_val, 3),
            }
        )
    return slots if has_any else [dict(p) for p in DEFAULT_442_POSITIONS]


def sync_world_from_t3db(conn: sqlite3.Connection, force: bool = False) -> dict[str, Any]:
    """Importa `stadiums`, `managers` e `formations` do `fifa_ng_db.db` se ainda não carregados."""
    ensure_world_tables(conn)
    meta = conn.execute(
        "SELECT source_db_path, source_meta_xml FROM project_meta WHERE id = 1"
    ).fetchone()
    if meta is None:
        return {"ok": False, "stadiums": 0, "managers": 0, "formations": 0, "mensagem": "Projeto sem metadados."}

    db_path = Path(str(meta["source_db_path"] or ""))
    meta_path = Path(str(meta["source_meta_xml"] or ""))
    if not db_path.is_file() or not meta_path.is_file():
        return {
            "ok": False,
            "stadiums": int(conn.execute("SELECT COUNT(*) FROM stadiums").fetchone()[0]),
            "managers": int(conn.execute("SELECT COUNT(*) FROM managers").fetchone()[0]),
            "formations": int(conn.execute("SELECT COUNT(*) FROM formations").fetchone()[0]),
            "mensagem": "Banco original fifa_ng_db.db / meta.xml não disponível neste computador.",
        }

    counts = {"stadiums": 0, "managers": 0, "formations": 0}
    warnings: list[str] = []

    # 1. Stadiums
    cur_st = int(conn.execute("SELECT COUNT(*) FROM stadiums").fetchone()[0])
    if force or cur_st == 0:
        try:
            st_data = read_table(db_path, meta_path, "stadiums")
            for row in st_data.get("rows", []):
                sid = _to_int(row.get("stadiumid"), -1)
                if sid < 0:
                    continue
                if not force and conn.execute("SELECT 1 FROM stadiums WHERE stadiumid = ?", (sid,)).fetchone():
                    continue
                name = str(row.get("name") or f"Estádio {sid}").strip()
                cap = max(0, _to_int(row.get("capacity"), 30000))
                nat = row.get("countrycode") if row.get("countrycode") is not None else row.get("nationid")
                yr = _to_int(row.get("yearbuilt"), 1990)
                conn.execute(
                    """
                    INSERT OR IGNORE INTO stadiums
                        (stadiumid, name, capacity, nationid, yearbuilt, is_custom, is_modified, raw_json)
                    VALUES (?, ?, ?, ?, ?, 0, 0, ?)
                    """,
                    (sid, name, cap, _to_int(nat, 0) if nat is not None else None, yr, json.dumps(row, ensure_ascii=False)),
                )
                counts["stadiums"] += 1
        except T3DBError as exc:
            warnings.append(f"stadiums: {exc}")

    # 2. Managers
    cur_mg = int(conn.execute("SELECT COUNT(*) FROM managers").fetchone()[0])
    if force or cur_mg == 0:
        try:
            mg_data = read_table(db_path, meta_path, "managers")
            for row in mg_data.get("rows", []):
                mid = _to_int(row.get("managerid"), -1)
                if mid < 0:
                    continue
                if not force and conn.execute("SELECT 1 FROM managers WHERE managerid = ?", (mid,)).fetchone():
                    continue
                fn = str(row.get("firstname") or "").strip()
                sn = str(row.get("surname") or "").strip()
                cn = str(row.get("commonname") or "").strip()
                nat = row.get("nationality")
                tid = row.get("teamid")
                conn.execute(
                    """
                    INSERT OR IGNORE INTO managers
                        (managerid, firstname, surname, commonname, nationality, teamid,
                         headassetid, suitcode, skintypecode, is_custom, is_modified, raw_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
                    """,
                    (
                        mid,
                        fn,
                        sn,
                        cn,
                        _to_int(nat, 0) if nat is not None else None,
                        _to_int(tid, 0) if tid not in (None, "", 0, -1) else None,
                        _to_int(row.get("headassetid"), 0),
                        _to_int(row.get("suitcode"), 0),
                        _to_int(row.get("skintypecode"), 1),
                        json.dumps(row, ensure_ascii=False),
                    ),
                )
                counts["managers"] += 1
        except T3DBError as exc:
            warnings.append(f"managers: {exc}")

    # 3. Formations
    cur_fm = int(conn.execute("SELECT COUNT(*) FROM formations").fetchone()[0])
    if force or cur_fm == 0:
        try:
            fm_data = read_table(db_path, meta_path, "formations")
            for row in fm_data.get("rows", []):
                fid = _to_int(row.get("formationid"), -1)
                if fid < 0:
                    continue
                if not force and conn.execute("SELECT 1 FROM formations WHERE formationid = ?", (fid,)).fetchone():
                    continue
                fname = str(row.get("formationname") or f"Formação {fid}").strip()
                tid = row.get("teamid")
                positions = _extract_positions_from_raw(row)
                conn.execute(
                    """
                    INSERT OR IGNORE INTO formations
                        (formationid, formationname, teamid, positions_json,
                         buildupspeed, builduppassing, chancecreationpassing,
                         chancecreationcrossing, chancecreationshooting,
                         defencepressure, defenceaggression, defenceteamwidth,
                         defencedefenderline, is_custom, is_modified, raw_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
                    """,
                    (
                        fid,
                        fname,
                        _to_int(tid, 0) if tid not in (None, "", 0, -1) else None,
                        json.dumps(positions, ensure_ascii=False),
                        max(1, min(100, _to_int(row.get("buildupspeed"), 50))),
                        max(1, min(100, _to_int(row.get("builduppassing"), 50))),
                        max(1, min(100, _to_int(row.get("chancecreationpassing"), 50))),
                        max(1, min(100, _to_int(row.get("chancecreationcrossing"), 50))),
                        max(1, min(100, _to_int(row.get("chancecreationshooting"), 50))),
                        max(1, min(100, _to_int(row.get("defencepressure"), 50))),
                        max(1, min(100, _to_int(row.get("defenceaggression"), 50))),
                        max(1, min(100, _to_int(row.get("defenceteamwidth"), 50))),
                        max(1, min(100, _to_int(row.get("defencedefenderline"), 50))),
                        json.dumps(row, ensure_ascii=False),
                    ),
                )
                counts["formations"] += 1
        except T3DBError as exc:
            warnings.append(f"formations: {exc}")

    conn.commit()
    return {
        "ok": True,
        "importados": counts,
        "stadiums": int(conn.execute("SELECT COUNT(*) FROM stadiums").fetchone()[0]),
        "managers": int(conn.execute("SELECT COUNT(*) FROM managers").fetchone()[0]),
        "formations": int(conn.execute("SELECT COUNT(*) FROM formations").fetchone()[0]),
        "avisos": warnings,
    }


def _next_id(conn: sqlite3.Connection, table: str, pk_col: str, start: int) -> int:
    row = conn.execute(f"SELECT MAX({pk_col}) AS m FROM {table}").fetchone()
    mx = int(row["m"]) if row and row["m"] is not None else 0
    return max(start, mx + 1)


# ─── Estádios ──────────────────────────────────────────────────────────────────

def list_stadiums(conn: sqlite3.Connection, search: str = "", limit: int = 200) -> list[dict[str, Any]]:
    ensure_world_tables(conn)
    term = search.strip()
    if term:
        like = f"%{term}%"
        rows = conn.execute(
            """
            SELECT s.*, n.nationname,
                   (SELECT COUNT(*) FROM teams t WHERE t.homestadium = s.stadiumid) AS total_clubes
            FROM stadiums s
            LEFT JOIN nations n ON n.nationid = s.nationid
            WHERE s.name LIKE ? OR CAST(s.stadiumid AS TEXT) LIKE ?
            ORDER BY s.is_modified DESC, s.name ASC
            LIMIT ?
            """,
            (like, f"{term}%", max(1, min(500, limit))),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT s.*, n.nationname,
                   (SELECT COUNT(*) FROM teams t WHERE t.homestadium = s.stadiumid) AS total_clubes
            FROM stadiums s
            LEFT JOIN nations n ON n.nationid = s.nationid
            ORDER BY s.is_modified DESC, s.name ASC
            LIMIT ?
            """,
            (max(1, min(500, limit)),),
        ).fetchall()
    return [
        {
            "stadiumid": int(r["stadiumid"]),
            "name": str(r["name"]),
            "capacity": int(r["capacity"]),
            "nationid": r["nationid"],
            "nationname": r["nationname"] or "",
            "yearbuilt": int(r["yearbuilt"]),
            "total_clubes": int(r["total_clubes"] or 0),
            "is_custom": bool(r["is_custom"]),
            "is_modified": bool(r["is_modified"]),
        }
        for r in rows
    ]


def create_stadium(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    ensure_world_tables(conn)
    name = str(payload.get("name") or "").strip()
    if not name:
        raise WorldServiceError("name", "Informe o nome do estádio.")
    sid = int(payload["stadiumid"]) if payload.get("stadiumid") else _next_id(conn, "stadiums", "stadiumid", 500)
    if conn.execute("SELECT 1 FROM stadiums WHERE stadiumid = ?", (sid,)).fetchone():
        raise WorldServiceError("stadiumid", f"Estádio com ID {sid} já existe.", status_code=409)
    cap = max(0, min(200000, _to_int(payload.get("capacity"), 30000)))
    yr = max(1850, min(2050, _to_int(payload.get("yearbuilt"), 2013)))
    nat = _to_int(payload.get("nationid"), 0) if payload.get("nationid") not in (None, "") else None
    raw = {"stadiumid": sid, "name": name, "capacity": cap, "yearbuilt": yr}
    if nat is not None:
        raw["countrycode"] = nat
    conn.execute(
        """
        INSERT INTO stadiums (stadiumid, name, capacity, nationid, yearbuilt, is_custom, is_modified, raw_json)
        VALUES (?, ?, ?, ?, ?, 1, 1, ?)
        """,
        (sid, name, cap, nat, yr, json.dumps(raw, ensure_ascii=False)),
    )
    conn.execute(
        "INSERT INTO audit_log (action, entity_type, entity_id, message) VALUES ('criacao_estadio', 'stadium', ?, ?)",
        (sid, f"Estádio '{name}' criado (ID {sid})."),
    )
    conn.commit()
    return {"stadiumid": sid, "name": name, "capacity": cap, "nationid": nat, "yearbuilt": yr, "is_custom": True, "is_modified": True}


def update_stadium(conn: sqlite3.Connection, stadiumid: int, payload: dict[str, Any]) -> dict[str, Any]:
    ensure_world_tables(conn)
    row = conn.execute("SELECT * FROM stadiums WHERE stadiumid = ?", (stadiumid,)).fetchone()
    if row is None:
        raise WorldServiceError("stadiumid", f"Estádio {stadiumid} não encontrado.", status_code=404)
    name = str(payload.get("name", row["name"]) or "").strip()
    if not name:
        raise WorldServiceError("name", "O nome do estádio não pode ficar vazio.")
    cap = max(0, min(200000, _to_int(payload.get("capacity", row["capacity"]), int(row["capacity"]))))
    yr = max(1850, min(2050, _to_int(payload.get("yearbuilt", row["yearbuilt"]), int(row["yearbuilt"]))))
    nat = payload.get("nationid", row["nationid"])
    nat_val = _to_int(nat, 0) if nat not in (None, "") else None
    raw = _parse_json(row["raw_json"])
    raw.update({"stadiumid": stadiumid, "name": name, "capacity": cap, "yearbuilt": yr})
    if nat_val is not None:
        raw["countrycode"] = nat_val
    conn.execute(
        """
        UPDATE stadiums
        SET name = ?, capacity = ?, nationid = ?, yearbuilt = ?, is_modified = 1, raw_json = ?
        WHERE stadiumid = ?
        """,
        (name, cap, nat_val, yr, json.dumps(raw, ensure_ascii=False), stadiumid),
    )
    conn.execute(
        "INSERT INTO audit_log (action, entity_type, entity_id, message) VALUES ('edicao_estadio', 'stadium', ?, ?)",
        (stadiumid, f"Estádio '{name}' atualizado (ID {stadiumid})."),
    )
    conn.commit()
    return {"stadiumid": stadiumid, "name": name, "capacity": cap, "nationid": nat_val, "yearbuilt": yr, "is_modified": True}


def assign_stadium_to_club(conn: sqlite3.Connection, stadiumid: int, teamid: int) -> dict[str, Any]:
    ensure_world_tables(conn)
    if not conn.execute("SELECT 1 FROM stadiums WHERE stadiumid = ?", (stadiumid,)).fetchone():
        raise WorldServiceError("stadiumid", f"Estádio {stadiumid} não encontrado.", status_code=404)
    team = conn.execute("SELECT teamid, teamname, raw_json FROM teams WHERE teamid = ?", (teamid,)).fetchone()
    if team is None:
        raise WorldServiceError("teamid", f"Clube {teamid} não encontrado.", status_code=404)
    raw = _parse_json(team["raw_json"])
    raw["homestadium"] = stadiumid
    raw["is_modified"] = True
    conn.execute(
        "UPDATE teams SET homestadium = ?, raw_json = ? WHERE teamid = ?",
        (stadiumid, json.dumps(raw, ensure_ascii=False), teamid),
    )
    conn.execute(
        "INSERT INTO audit_log (action, entity_type, entity_id, message) VALUES ('estadio_clube', 'team', ?, ?)",
        (teamid, f"Estádio {stadiumid} atribuído ao clube '{team['teamname']}'."),
    )
    conn.commit()
    return {"stadiumid": stadiumid, "teamid": teamid, "teamname": str(team["teamname"])}


# ─── Treinadores ───────────────────────────────────────────────────────────────

def list_managers(conn: sqlite3.Connection, search: str = "", limit: int = 200) -> list[dict[str, Any]]:
    ensure_world_tables(conn)
    term = search.strip()
    if term:
        like = f"%{term}%"
        rows = conn.execute(
            """
            SELECT m.*, n.nationname, t.teamname
            FROM managers m
            LEFT JOIN nations n ON n.nationid = m.nationality
            LEFT JOIN teams t ON t.teamid = m.teamid
            WHERE m.firstname LIKE ? OR m.surname LIKE ? OR m.commonname LIKE ?
               OR t.teamname LIKE ? OR CAST(m.managerid AS TEXT) LIKE ?
            ORDER BY m.is_modified DESC, m.surname ASC, m.firstname ASC
            LIMIT ?
            """,
            (like, like, like, like, f"{term}%", max(1, min(500, limit))),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT m.*, n.nationname, t.teamname
            FROM managers m
            LEFT JOIN nations n ON n.nationid = m.nationality
            LEFT JOIN teams t ON t.teamid = m.teamid
            ORDER BY m.is_modified DESC, m.surname ASC, m.firstname ASC
            LIMIT ?
            """,
            (max(1, min(500, limit)),),
        ).fetchall()
    return [
        {
            "managerid": int(r["managerid"]),
            "firstname": str(r["firstname"] or ""),
            "surname": str(r["surname"] or ""),
            "commonname": str(r["commonname"] or ""),
            "nationality": r["nationality"],
            "nationname": r["nationname"] or "",
            "teamid": r["teamid"],
            "teamname": r["teamname"] or "",
            "headassetid": int(r["headassetid"] or 0),
            "suitcode": int(r["suitcode"] or 0),
            "skintypecode": int(r["skintypecode"] or 1),
            "is_custom": bool(r["is_custom"]),
            "is_modified": bool(r["is_modified"]),
        }
        for r in rows
    ]


def create_manager(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    ensure_world_tables(conn)
    fn = str(payload.get("firstname") or "").strip()
    sn = str(payload.get("surname") or "").strip()
    cn = str(payload.get("commonname") or "").strip()
    if not (fn or sn or cn):
        raise WorldServiceError("surname", "Informe pelo menos nome, sobrenome ou apelido do treinador.")
    mid = int(payload["managerid"]) if payload.get("managerid") else _next_id(conn, "managers", "managerid", 50000)
    if conn.execute("SELECT 1 FROM managers WHERE managerid = ?", (mid,)).fetchone():
        raise WorldServiceError("managerid", f"Treinador com ID {mid} já existe.", status_code=409)
    nat = _to_int(payload.get("nationality"), 0) if payload.get("nationality") not in (None, "") else None
    tid = _to_int(payload.get("teamid"), 0) if payload.get("teamid") not in (None, "", 0) else None
    head = max(0, _to_int(payload.get("headassetid"), 0))
    suit = max(0, min(50, _to_int(payload.get("suitcode"), 0)))
    skin = max(1, min(10, _to_int(payload.get("skintypecode"), 1)))
    raw = {
        "managerid": mid,
        "firstname": fn,
        "surname": sn,
        "commonname": cn,
        "headassetid": head,
        "suitcode": suit,
        "skintypecode": skin,
    }
    if nat is not None:
        raw["nationality"] = nat
    if tid is not None:
        raw["teamid"] = tid
    conn.execute(
        """
        INSERT INTO managers
            (managerid, firstname, surname, commonname, nationality, teamid,
             headassetid, suitcode, skintypecode, is_custom, is_modified, raw_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?)
        """,
        (mid, fn, sn, cn, nat, tid, head, suit, skin, json.dumps(raw, ensure_ascii=False)),
    )
    label = cn or f"{fn} {sn}".strip()
    conn.execute(
        "INSERT INTO audit_log (action, entity_type, entity_id, message) VALUES ('criacao_treinador', 'manager', ?, ?)",
        (mid, f"Treinador '{label}' criado (ID {mid})."),
    )
    conn.commit()
    return {"managerid": mid, "firstname": fn, "surname": sn, "commonname": cn, "nationality": nat, "teamid": tid, "headassetid": head, "suitcode": suit, "skintypecode": skin, "is_custom": True, "is_modified": True}


def update_manager(conn: sqlite3.Connection, managerid: int, payload: dict[str, Any]) -> dict[str, Any]:
    ensure_world_tables(conn)
    row = conn.execute("SELECT * FROM managers WHERE managerid = ?", (managerid,)).fetchone()
    if row is None:
        raise WorldServiceError("managerid", f"Treinador {managerid} não encontrado.", status_code=404)
    fn = str(payload.get("firstname", row["firstname"]) or "").strip()
    sn = str(payload.get("surname", row["surname"]) or "").strip()
    cn = str(payload.get("commonname", row["commonname"]) or "").strip()
    if not (fn or sn or cn):
        raise WorldServiceError("surname", "O treinador precisa ter nome, sobrenome ou apelido.")
    nat_raw = payload.get("nationality", row["nationality"])
    nat = _to_int(nat_raw, 0) if nat_raw not in (None, "") else None
    tid_raw = payload.get("teamid", row["teamid"])
    tid = _to_int(tid_raw, 0) if tid_raw not in (None, "", 0) else None
    head = max(0, _to_int(payload.get("headassetid", row["headassetid"]), 0))
    suit = max(0, min(50, _to_int(payload.get("suitcode", row["suitcode"]), 0)))
    skin = max(1, min(10, _to_int(payload.get("skintypecode", row["skintypecode"]), 1)))

    raw = _parse_json(row["raw_json"])
    raw.update({
        "managerid": managerid,
        "firstname": fn,
        "surname": sn,
        "commonname": cn,
        "headassetid": head,
        "suitcode": suit,
        "skintypecode": skin,
    })
    if nat is not None:
        raw["nationality"] = nat
    if tid is not None:
        raw["teamid"] = tid
    conn.execute(
        """
        UPDATE managers
        SET firstname = ?, surname = ?, commonname = ?, nationality = ?, teamid = ?,
            headassetid = ?, suitcode = ?, skintypecode = ?, is_modified = 1, raw_json = ?
        WHERE managerid = ?
        """,
        (fn, sn, cn, nat, tid, head, suit, skin, json.dumps(raw, ensure_ascii=False), managerid),
    )
    label = cn or f"{fn} {sn}".strip()
    conn.execute(
        "INSERT INTO audit_log (action, entity_type, entity_id, message) VALUES ('edicao_treinador', 'manager', ?, ?)",
        (managerid, f"Treinador '{label}' atualizado (ID {managerid})."),
    )
    conn.commit()
    return {"managerid": managerid, "firstname": fn, "surname": sn, "commonname": cn, "nationality": nat, "teamid": tid, "headassetid": head, "suitcode": suit, "skintypecode": skin, "is_modified": True}


# ─── Formações e Táticas ───────────────────────────────────────────────────────

def list_formations(conn: sqlite3.Connection, search: str = "", limit: int = 200) -> list[dict[str, Any]]:
    ensure_world_tables(conn)
    term = search.strip()
    if term:
        like = f"%{term}%"
        rows = conn.execute(
            """
            SELECT f.*, t.teamname
            FROM formations f
            LEFT JOIN teams t ON t.teamid = f.teamid
            WHERE f.formationname LIKE ? OR t.teamname LIKE ? OR CAST(f.formationid AS TEXT) LIKE ?
            ORDER BY f.is_modified DESC, f.formationname ASC
            LIMIT ?
            """,
            (like, like, f"{term}%", max(1, min(500, limit))),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT f.*, t.teamname
            FROM formations f
            LEFT JOIN teams t ON t.teamid = f.teamid
            ORDER BY f.is_modified DESC, f.formationname ASC
            LIMIT ?
            """,
            (max(1, min(500, limit)),),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        try:
            pos = json.loads(r["positions_json"] or "[]")
            if not isinstance(pos, list) or len(pos) != 11:
                pos = [dict(p) for p in DEFAULT_442_POSITIONS]
        except Exception:
            pos = [dict(p) for p in DEFAULT_442_POSITIONS]
        out.append(
            {
                "formationid": int(r["formationid"]),
                "formationname": str(r["formationname"]),
                "teamid": r["teamid"],
                "teamname": r["teamname"] or "",
                "positions": pos,
                **{k: int(r[k]) for k in TACTIC_FIELDS},
                "is_custom": bool(r["is_custom"]),
                "is_modified": bool(r["is_modified"]),
            }
        )
    return out


def _normalize_positions(raw_positions: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_positions, list) or len(raw_positions) != 11:
        return [dict(p) for p in DEFAULT_442_POSITIONS]
    cleaned: list[dict[str, Any]] = []
    for i, item in enumerate(raw_positions):
        d = DEFAULT_442_POSITIONS[i]
        if not isinstance(item, dict):
            cleaned.append(dict(d))
            continue
        cleaned.append(
            {
                "slot": i,
                "position": max(0, min(27, _to_int(item.get("position"), d["position"]))),
                "x": round(max(0.03, min(0.97, _to_float(item.get("x"), d["x"]))), 3),
                "y": round(max(0.04, min(0.96, _to_float(item.get("y"), d["y"]))), 3),
            }
        )
    return cleaned


def create_formation(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    ensure_world_tables(conn)
    fname = str(payload.get("formationname") or "").strip()
    if not fname:
        raise WorldServiceError("formationname", "Informe o nome da formação (ex.: 4-3-3 Ofensivo).")
    fid = int(payload["formationid"]) if payload.get("formationid") else _next_id(conn, "formations", "formationid", 500)
    if conn.execute("SELECT 1 FROM formations WHERE formationid = ?", (fid,)).fetchone():
        raise WorldServiceError("formationid", f"Formação com ID {fid} já existe.", status_code=409)
    tid = _to_int(payload.get("teamid"), 0) if payload.get("teamid") not in (None, "", 0) else None
    positions = _normalize_positions(payload.get("positions"))
    tactics = {k: max(1, min(100, _to_int(payload.get(k), 50))) for k in TACTIC_FIELDS}

    raw: dict[str, Any] = {"formationid": fid, "formationname": fname, **tactics}
    if tid is not None:
        raw["teamid"] = tid
    for p in positions:
        i = p["slot"]
        raw[f"offset{i}x"] = p["x"]
        raw[f"offset{i}y"] = p["y"]
        raw[f"position{i}"] = p["position"]

    conn.execute(
        """
        INSERT INTO formations
            (formationid, formationname, teamid, positions_json,
             buildupspeed, builduppassing, chancecreationpassing,
             chancecreationcrossing, chancecreationshooting,
             defencepressure, defenceaggression, defenceteamwidth,
             defencedefenderline, is_custom, is_modified, raw_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?)
        """,
        (
            fid,
            fname,
            tid,
            json.dumps(positions, ensure_ascii=False),
            *[tactics[k] for k in TACTIC_FIELDS],
            json.dumps(raw, ensure_ascii=False),
        ),
    )
    conn.execute(
        "INSERT INTO audit_log (action, entity_type, entity_id, message) VALUES ('criacao_formacao', 'formation', ?, ?)",
        (fid, f"Formação '{fname}' criada (ID {fid})."),
    )
    conn.commit()
    return {"formationid": fid, "formationname": fname, "teamid": tid, "positions": positions, **tactics, "is_custom": True, "is_modified": True}


def update_formation(conn: sqlite3.Connection, formationid: int, payload: dict[str, Any]) -> dict[str, Any]:
    ensure_world_tables(conn)
    row = conn.execute("SELECT * FROM formations WHERE formationid = ?", (formationid,)).fetchone()
    if row is None:
        raise WorldServiceError("formationid", f"Formação {formationid} não encontrada.", status_code=404)
    fname = str(payload.get("formationname", row["formationname"]) or "").strip()
    if not fname:
        raise WorldServiceError("formationname", "O nome da formação não pode ficar vazio.")
    tid_raw = payload.get("teamid", row["teamid"])
    tid = _to_int(tid_raw, 0) if tid_raw not in (None, "", 0) else None
    positions = (
        _normalize_positions(payload["positions"])
        if "positions" in payload
        else _normalize_positions(json.loads(row["positions_json"] or "[]"))
    )
    tactics = {
        k: max(1, min(100, _to_int(payload.get(k, row[k]), int(row[k]))))
        for k in TACTIC_FIELDS
    }

    raw = _parse_json(row["raw_json"])
    raw.update({"formationid": formationid, "formationname": fname, **tactics})
    if tid is not None:
        raw["teamid"] = tid
    for p in positions:
        i = p["slot"]
        raw[f"offset{i}x"] = p["x"]
        raw[f"offset{i}y"] = p["y"]
        raw[f"position{i}"] = p["position"]

    conn.execute(
        """
        UPDATE formations
        SET formationname = ?, teamid = ?, positions_json = ?,
            buildupspeed = ?, builduppassing = ?, chancecreationpassing = ?,
            chancecreationcrossing = ?, chancecreationshooting = ?,
            defencepressure = ?, defenceaggression = ?, defenceteamwidth = ?,
            defencedefenderline = ?, is_modified = 1, raw_json = ?
        WHERE formationid = ?
        """,
        (
            fname,
            tid,
            json.dumps(positions, ensure_ascii=False),
            *[tactics[k] for k in TACTIC_FIELDS],
            json.dumps(raw, ensure_ascii=False),
            formationid,
        ),
    )
    conn.execute(
        "INSERT INTO audit_log (action, entity_type, entity_id, message) VALUES ('edicao_formacao', 'formation', ?, ?)",
        (formationid, f"Formação '{fname}' atualizada (ID {formationid})."),
    )
    conn.commit()
    return {"formationid": formationid, "formationname": fname, "teamid": tid, "positions": positions, **tactics, "is_modified": True}
