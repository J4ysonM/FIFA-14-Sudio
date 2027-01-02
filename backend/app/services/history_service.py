"""Serviço SQLite de histórico de alterações e Desfazer (Undo LIFO) sem alterar schema.sql."""

from __future__ import annotations

import json
import sqlite3
from typing import Any


class HistoryServiceError(Exception):
    """Erro ao consultar histórico ou executar Desfazer."""

    def __init__(self, campo: str, mensagem: str, status_code: int = 422) -> None:
        super().__init__(mensagem)
        self.campo = campo
        self.mensagem = mensagem
        self.status_code = status_code


def ensure_history_table(conn: sqlite3.Connection) -> None:
    """Cria a tabela auxiliar `undo_stack` de forma preguiçosa."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS undo_stack (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            action        TEXT    NOT NULL,
            entity_type   TEXT    NOT NULL,
            entity_id     INTEGER,
            summary       TEXT    NOT NULL,
            snapshot_json TEXT    NOT NULL DEFAULT '{}',
            created_at    TEXT    NOT NULL DEFAULT (datetime('now')),
            undone_at     TEXT
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_undo_stack_active ON undo_stack(undone_at, id DESC)"
    )


def record_undo(
    conn: sqlite3.Connection,
    action: str,
    entity_type: str,
    entity_id: int | None,
    summary: str,
    snapshot: dict[str, Any],
) -> int:
    """Empilha um passo reversível dentro da transação SQLite atual (sem dar commit)."""
    ensure_history_table(conn)
    cur = conn.execute(
        """
        INSERT INTO undo_stack (action, entity_type, entity_id, summary, snapshot_json)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            action,
            entity_type,
            entity_id,
            summary,
            json.dumps(snapshot, ensure_ascii=False),
        ),
    )
    return int(cur.lastrowid)


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {str(r["name"]) for r in rows}


def _insert_row_dict(conn: sqlite3.Connection, table: str, row_dict: dict[str, Any], or_replace: bool = False) -> None:
    allowed = _table_columns(conn, table)
    filtered = {k: v for k, v in row_dict.items() if k in allowed}
    if not filtered:
        return
    cols = list(filtered.keys())
    placeholders = ", ".join(["?"] * len(cols))
    verb = "INSERT OR REPLACE" if or_replace else "INSERT OR IGNORE"
    conn.execute(
        f"{verb} INTO {table} ({', '.join(cols)}) VALUES ({placeholders})",
        [filtered[c] for c in cols],
    )


def _apply_undo_snapshot(conn: sqlite3.Connection, action: str, snap: dict[str, Any]) -> None:
    """Executa a reversão exata de um item do `undo_stack`."""
    from backend.app.services.clubs_service import ensure_club_tables

    ensure_club_tables(conn)

    if action == "player_update":
        pid = int(snap["playerid"])
        before = snap.get("before", {})
        if not before:
            return
        allowed = _table_columns(conn, "players")
        fields = [k for k in before.keys() if k in allowed and k != "playerid"]
        if not fields:
            return
        set_sql = ", ".join(f"{col} = ?" for col in fields)
        conn.execute(
            f"UPDATE players SET {set_sql} WHERE playerid = ?",
            [before[c] for c in fields] + [pid],
        )
        return

    if action == "player_create":
        pid = int(snap["playerid"])
        row = conn.execute(
            "SELECT firstnameid, lastnameid, commonnameid, playerjerseynameid, is_custom FROM players WHERE playerid = ?",
            (pid,),
        ).fetchone()
        if row is not None:
            candidate_names = {
                int(row["firstnameid"]),
                int(row["lastnameid"]),
                int(row["commonnameid"]),
                int(row["playerjerseynameid"]),
            }
            candidate_names.discard(0)
            conn.execute("DELETE FROM players WHERE playerid = ?", (pid,))
            for nid in sorted(candidate_names):
                still_used = conn.execute(
                    """
                    SELECT 1 FROM players
                    WHERE firstnameid = ? OR lastnameid = ? OR commonnameid = ? OR playerjerseynameid = ?
                    LIMIT 1
                    """,
                    (nid, nid, nid, nid),
                ).fetchone()
                if still_used is None:
                    conn.execute("DELETE FROM playernames WHERE nameid = ?", (nid,))
                    conn.execute(
                        "INSERT OR IGNORE INTO id_pool (entity_type, entity_id) VALUES ('name', ?)",
                        (nid,),
                    )
            if int(row["is_custom"]) == 1:
                conn.execute(
                    "INSERT OR IGNORE INTO id_pool (entity_type, entity_id) VALUES ('player', ?)",
                    (pid,),
                )
        return

    if action == "player_delete":
        player_row = snap.get("player")
        names_rows = snap.get("names", [])
        links_rows = snap.get("links", [])
        if not player_row:
            return
        pid = int(player_row["playerid"])
        for nr in names_rows:
            _insert_row_dict(conn, "playernames", nr, or_replace=True)
            conn.execute(
                "DELETE FROM id_pool WHERE entity_type = 'name' AND entity_id = ?",
                (int(nr["nameid"]),),
            )
        _insert_row_dict(conn, "players", player_row, or_replace=True)
        conn.execute(
            "DELETE FROM id_pool WHERE entity_type = 'player' AND entity_id = ?",
            (pid,),
        )
        for lr in links_rows:
            if conn.execute("SELECT 1 FROM teams WHERE teamid = ?", (int(lr["teamid"]),)).fetchone():
                _insert_row_dict(conn, "teamplayerlinks", lr, or_replace=False)
        return

    if action == "squad_add":
        tid = int(snap["teamid"])
        pid = int(snap["playerid"])
        conn.execute("DELETE FROM teamplayerlinks WHERE teamid = ? AND playerid = ?", (tid, pid))
        for prev_cap in snap.get("prev_captains", []):
            conn.execute(
                "UPDATE teamplayerlinks SET is_captain = 1, raw_json = ? WHERE teamid = ? AND playerid = ?",
                (prev_cap.get("raw_json", "{}"), tid, int(prev_cap["playerid"])),
            )
        return

    if action == "squad_update":
        tid = int(snap["teamid"])
        pid = int(snap["playerid"])
        before = snap.get("before")
        if before:
            conn.execute(
                """
                UPDATE teamplayerlinks
                SET jerseynumber = ?, position = ?, is_captain = ?, raw_json = ?
                WHERE teamid = ? AND playerid = ?
                """,
                (
                    int(before["jerseynumber"]),
                    int(before["position"]),
                    int(before["is_captain"]),
                    before.get("raw_json", "{}"),
                    tid,
                    pid,
                ),
            )
        for prev_cap in snap.get("prev_captains", []):
            conn.execute(
                "UPDATE teamplayerlinks SET is_captain = 1, raw_json = ? WHERE teamid = ? AND playerid = ?",
                (prev_cap.get("raw_json", "{}"), tid, int(prev_cap["playerid"])),
            )
        return

    if action == "squad_remove":
        link_row = snap.get("link")
        if link_row:
            if conn.execute("SELECT 1 FROM teams WHERE teamid = ?", (int(link_row["teamid"]),)).fetchone() and conn.execute(
                "SELECT 1 FROM players WHERE playerid = ?", (int(link_row["playerid"]),)
            ).fetchone():
                _insert_row_dict(conn, "teamplayerlinks", link_row, or_replace=False)
        return

    if action == "transfer":
        pid = int(snap["playerid"])
        dest_id = snap.get("to_teamid")
        if snap.get("added_dest") and dest_id is not None:
            conn.execute(
                "DELETE FROM teamplayerlinks WHERE teamid = ? AND playerid = ?",
                (int(dest_id), pid),
            )
        for prev_cap in snap.get("prev_dest_captains", []):
            conn.execute(
                "UPDATE teamplayerlinks SET is_captain = 1, raw_json = ? WHERE teamid = ? AND playerid = ?",
                (prev_cap.get("raw_json", "{}"), int(dest_id), int(prev_cap["playerid"])),
            )
        removed_src = snap.get("removed_source_link")
        if removed_src:
            if conn.execute("SELECT 1 FROM teams WHERE teamid = ?", (int(removed_src["teamid"]),)).fetchone() and conn.execute(
                "SELECT 1 FROM players WHERE playerid = ?", (pid,)
            ).fetchone():
                _insert_row_dict(conn, "teamplayerlinks", removed_src, or_replace=False)
        return

    if action == "club_create":
        tid = int(snap["teamid"])
        conn.execute("DELETE FROM teams WHERE teamid = ?", (tid,))
        return

    if action == "club_update":
        tid = int(snap["teamid"])
        before = snap.get("before", {})
        if before:
            allowed = _table_columns(conn, "teams")
            fields = [k for k in before.keys() if k in allowed and k != "teamid"]
            if fields:
                set_sql = ", ".join(f"{col} = ?" for col in fields)
                conn.execute(
                    f"UPDATE teams SET {set_sql} WHERE teamid = ?",
                    [before[c] for c in fields] + [tid],
                )
        return

    if action == "club_delete":
        team_row = snap.get("team")
        if team_row:
            _insert_row_dict(conn, "teams", team_row, or_replace=True)
            for kr in snap.get("kits", []):
                _insert_row_dict(conn, "team_kits", kr, or_replace=True)
            for lr in snap.get("links", []):
                if conn.execute("SELECT 1 FROM players WHERE playerid = ?", (int(lr["playerid"]),)).fetchone():
                    _insert_row_dict(conn, "teamplayerlinks", lr, or_replace=False)
        return

    if action == "league_create":
        lid = int(snap["leagueid"])
        conn.execute("UPDATE teams SET leagueid = NULL WHERE leagueid = ?", (lid,))
        conn.execute("DELETE FROM leagues WHERE leagueid = ?", (lid,))
        return

    if action == "league_update":
        lid = int(snap["leagueid"])
        before = snap.get("before", {})
        if before:
            allowed = _table_columns(conn, "leagues")
            fields = [k for k in before.keys() if k in allowed and k != "leagueid"]
            if fields:
                set_sql = ", ".join(f"{col} = ?" for col in fields)
                conn.execute(
                    f"UPDATE leagues SET {set_sql} WHERE leagueid = ?",
                    [before[c] for c in fields] + [lid],
                )
        return

    if action == "league_delete":
        lg_row = snap.get("league")
        if lg_row:
            _insert_row_dict(conn, "leagues", lg_row, or_replace=True)
            for tid in snap.get("club_ids", []):
                conn.execute("UPDATE teams SET leagueid = ? WHERE teamid = ?", (int(lg_row["leagueid"]), int(tid)))
        return

    if action == "kit_update":
        tid = int(snap["teamid"])
        ktype = str(snap["kit_type"])
        before = snap.get("before")
        if before is None:
            conn.execute("DELETE FROM team_kits WHERE teamid = ? AND kit_type = ?", (tid, ktype))
        else:
            _insert_row_dict(conn, "team_kits", before, or_replace=True)
        return

    if action == "crash_autofix":
        # Restaura exatamente o estado anterior em ordem inversa
        for op in reversed(snap.get("ops", [])):
            op_kind = op.get("op")
            table = op.get("table")
            if table not in ("players", "teamplayerlinks", "teams", "leagues"):
                continue
            row = op.get("row")
            if not isinstance(row, dict):
                continue
            if op_kind == "restore_deleted":
                _insert_row_dict(conn, table, row, or_replace=False)
            elif op_kind == "restore_updated":
                pk_col = op.get("pk_col")
                pk_val = op.get("pk_val")
                allowed = _table_columns(conn, table)
                if pk_col not in allowed:
                    continue
                fields = [k for k in row.keys() if k in allowed and k != pk_col]
                if not fields:
                    continue
                set_sql = ", ".join(f"{col} = ?" for col in fields)
                conn.execute(
                    f"UPDATE {table} SET {set_sql} WHERE {pk_col} = ?",
                    [row[c] for c in fields] + [pk_val],
                )
        return

    raise HistoryServiceError("action", f"Ação '{action}' não suporta desfazer automático.")


def get_history_summary(conn: sqlite3.Connection, limit: int = 100, search: str = "") -> dict[str, Any]:
    """Retorna o estado do Undo (LIFO), lista de alterações reversíveis e log de auditoria."""
    ensure_history_table(conn)
    lim = max(1, min(300, limit))
    term = search.strip()

    active_rows = conn.execute(
        "SELECT id, action, entity_type, entity_id, summary, created_at FROM undo_stack WHERE undone_at IS NULL ORDER BY id DESC LIMIT 1"
    ).fetchone()
    undo_count = int(
        conn.execute("SELECT COUNT(*) AS total FROM undo_stack WHERE undone_at IS NULL").fetchone()["total"]
    )
    next_undo = (
        {
            "id": int(active_rows["id"]),
            "action": active_rows["action"],
            "entity_type": active_rows["entity_type"],
            "entity_id": active_rows["entity_id"],
            "summary": active_rows["summary"],
            "created_at": active_rows["created_at"],
        }
        if active_rows is not None
        else None
    )

    if lim == 1 and not term:
        return {
            "undo_available": next_undo is not None,
            "undo_count": undo_count,
            "next_undo": next_undo,
            "undo_items": [next_undo] if next_undo else [],
            "audit_items": [],
        }

    if term:
        like = f"%{term}%"
        u_rows = conn.execute(
            """
            SELECT id, action, entity_type, entity_id, summary, created_at, undone_at
            FROM undo_stack
            WHERE summary LIKE ? OR action LIKE ? OR CAST(COALESCE(entity_id, '') AS TEXT) LIKE ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (like, like, f"{term}%", lim),
        ).fetchall()
        a_rows = conn.execute(
            """
            SELECT id, action, entity_type, entity_id, message, created_at
            FROM audit_log
            WHERE message LIKE ? OR action LIKE ? OR CAST(COALESCE(entity_id, '') AS TEXT) LIKE ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (like, like, f"{term}%", lim),
        ).fetchall()
    else:
        u_rows = conn.execute(
            """
            SELECT id, action, entity_type, entity_id, summary, created_at, undone_at
            FROM undo_stack
            ORDER BY id DESC
            LIMIT ?
            """,
            (lim,),
        ).fetchall()
        a_rows = conn.execute(
            """
            SELECT id, action, entity_type, entity_id, message, created_at
            FROM audit_log
            ORDER BY id DESC
            LIMIT ?
            """,
            (lim,),
        ).fetchall()

    top_id = next_undo["id"] if next_undo else None
    undo_items = [
        {
            "id": int(r["id"]),
            "action": r["action"],
            "entity_type": r["entity_type"],
            "entity_id": r["entity_id"],
            "summary": r["summary"],
            "created_at": r["created_at"],
            "undone_at": r["undone_at"],
            "undone": r["undone_at"] is not None,
            "is_top": top_id is not None and int(r["id"]) == top_id,
        }
        for r in u_rows
    ]
    audit_items = [
        {
            "id": int(r["id"]),
            "action": r["action"],
            "entity_type": r["entity_type"],
            "entity_id": r["entity_id"],
            "message": r["message"],
            "created_at": r["created_at"],
        }
        for r in a_rows
    ]

    return {
        "undo_available": next_undo is not None,
        "undo_count": undo_count,
        "next_undo": next_undo,
        "undo_items": undo_items,
        "audit_items": audit_items,
    }


def undo_last(conn: sqlite3.Connection) -> dict[str, Any]:
    """Desfaz a última alteração reversível (LIFO)."""
    ensure_history_table(conn)
    row = conn.execute(
        "SELECT * FROM undo_stack WHERE undone_at IS NULL ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HistoryServiceError("undo", "Não há alterações para desfazer.", 404)

    snap = json.loads(row["snapshot_json"] or "{}")
    _apply_undo_snapshot(conn, str(row["action"]), snap)
    conn.execute("UPDATE undo_stack SET undone_at = datetime('now') WHERE id = ?", (int(row["id"]),))
    conn.execute("UPDATE project_meta SET updated_at = datetime('now') WHERE id = 1")
    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, entity_id, message, details_json)
        VALUES ('desfazer_acao', ?, ?, ?, ?)
        """,
        (
            row["entity_type"],
            row["entity_id"],
            f"Desfeito: {row['summary']}",
            json.dumps({"undo_id": int(row["id"]), "acao_revertida": row["action"]}, ensure_ascii=False),
        ),
    )
    conn.commit()

    meta = get_history_summary(conn, limit=1)
    return {
        "undone": True,
        "id": int(row["id"]),
        "action": row["action"],
        "entity_type": row["entity_type"],
        "entity_id": row["entity_id"],
        "summary": row["summary"],
        "reverted_count": 1,
        "undo_count": meta["undo_count"],
        "next_undo": meta["next_undo"],
    }


def undo_to_entry(conn: sqlite3.Connection, target_id: int) -> dict[str, Any]:
    """Desfaz em ordem LIFO todas as alterações ativas até incluir `target_id`."""
    ensure_history_table(conn)
    target = conn.execute(
        "SELECT id, summary, undone_at FROM undo_stack WHERE id = ?", (target_id,)
    ).fetchone()
    if target is None:
        raise HistoryServiceError("entry_id", "Registro de histórico não encontrado.", 404)
    if target["undone_at"] is not None:
        raise HistoryServiceError("entry_id", "Esta alteração já foi desfeita.", 409)

    rows = conn.execute(
        "SELECT * FROM undo_stack WHERE undone_at IS NULL AND id >= ? ORDER BY id DESC",
        (target_id,),
    ).fetchall()
    if not rows:
        raise HistoryServiceError("undo", "Não há alterações para desfazer.", 404)

    for row in rows:
        snap = json.loads(row["snapshot_json"] or "{}")
        _apply_undo_snapshot(conn, str(row["action"]), snap)
        conn.execute("UPDATE undo_stack SET undone_at = datetime('now') WHERE id = ?", (int(row["id"]),))

    conn.execute("UPDATE project_meta SET updated_at = datetime('now') WHERE id = 1")
    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, entity_id, message, details_json)
        VALUES ('desfazer_acao', 'project', ?, ?, ?)
        """,
        (
            target_id,
            f"{len(rows)} alteração(ões) desfeita(s) até: {target['summary']}",
            json.dumps({"target_id": target_id, "reverted_count": len(rows)}, ensure_ascii=False),
        ),
    )
    conn.commit()

    meta = get_history_summary(conn, limit=1)
    return {
        "undone": True,
        "id": target_id,
        "summary": target["summary"],
        "reverted_count": len(rows),
        "undo_count": meta["undo_count"],
        "next_undo": meta["next_undo"],
    }
