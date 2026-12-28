"""Inicializador e utilitários base do banco SQLite de projeto do FIFA 14 Studio."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def compute_sha256(file_path: Path) -> str:
    """Calcula SHA-256 do fifa_ng_db.db original para rastrear alterações e backups."""
    digest = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def get_connection(project_db_path: Path) -> sqlite3.Connection:
    """Abre conexão SQLite com foreign keys e WAL sempre habilitados."""
    conn = sqlite3.connect(project_db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_project_db(
    project_db_path: Path,
    project_name: str,
    fifa_install_path: Path,
    source_db_path: Path,
    source_meta_xml: Path,
) -> Path:
    """Cria um novo arquivo SQLite de projeto isolado com o schema oficial."""
    project_db_path.parent.mkdir(parents=True, exist_ok=True)
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    source_hash = compute_sha256(source_db_path) if source_db_path.exists() else "PENDING"

    with get_connection(project_db_path) as conn:
        conn.executescript(schema_sql)
        conn.execute(
            """
            INSERT OR REPLACE INTO project_meta (
                id, project_name, fifa_install_path, source_db_path,
                source_meta_xml, source_db_sha256
            ) VALUES (1, ?, ?, ?, ?, ?)
            """,
            (
                project_name,
                str(fifa_install_path),
                str(source_db_path),
                str(source_meta_xml),
                source_hash,
            ),
        )
        # Registro 0 representa "sem nome" (ex: commonnameid = 0)
        conn.execute(
            """
            INSERT OR IGNORE INTO playernames (nameid, name, commentaryid, source_table)
            VALUES (0, '', 0, 'playernames')
            """
        )
        conn.execute(
            """
            INSERT INTO audit_log (action, message)
            VALUES ('PROJECT_CREATE', ?)
            """,
            (f"Projeto '{project_name}' criado com banco isolado.",),
        )
        conn.commit()

    return project_db_path


def allocate_player_id(conn: sqlite3.Connection) -> int:
    """Obtém o próximo ID único de jogador reutilizando o pool de IDs livres."""
    row = conn.execute(
        "SELECT entity_id FROM id_pool WHERE entity_type = 'player' ORDER BY entity_id ASC LIMIT 1"
    ).fetchone()
    if row is not None:
        player_id = int(row["entity_id"])
        conn.execute(
            "DELETE FROM id_pool WHERE entity_type = 'player' AND entity_id = ?",
            (player_id,),
        )
        return player_id

    meta = conn.execute(
        "SELECT next_custom_playerid FROM project_meta WHERE id = 1"
    ).fetchone()
    player_id = int(meta["next_custom_playerid"])
    conn.execute(
        "UPDATE project_meta SET next_custom_playerid = ?, updated_at = datetime('now') WHERE id = 1",
        (player_id + 1,),
    )
    return player_id


def delete_player_safely(conn: sqlite3.Connection, player_id: int) -> bool:
    """Remove jogador, limpa vínculos em cascata e devolve o ID ao pool se for custom."""
    player = conn.execute(
        "SELECT playerid, is_custom FROM players WHERE playerid = ?",
        (player_id,),
    ).fetchone()
    if player is None:
        return False

    linked_teams = conn.execute(
        "SELECT COUNT(*) AS total FROM teamplayerlinks WHERE playerid = ?",
        (player_id,),
    ).fetchone()["total"]

    conn.execute("DELETE FROM players WHERE playerid = ?", (player_id,))

    if player["is_custom"] == 1:
        conn.execute(
            "INSERT OR IGNORE INTO id_pool (entity_type, entity_id) VALUES ('player', ?)",
            (player_id,),
        )

    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, entity_id, message, details_json)
        VALUES ('PLAYER_DELETE', 'player', ?, ?, ?)
        """,
        (
            player_id,
            f"Jogador {player_id} excluído com {linked_teams} vínculo(s) removido(s).",
            f'{{"removed_links": {linked_teams}, "returned_to_pool": {bool(player["is_custom"])}}}',
        ),
    )
    return True
