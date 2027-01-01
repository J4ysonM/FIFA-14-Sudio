"""Serviço SQLite para transferências, gestão de elenco, criação manual e clonagem de jogadores."""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from typing import Any

from backend.app.db.init_db import allocate_player_id
from backend.app.services.history_service import record_undo
from backend.app.services.validator import ATTRIBUTE_COLUMNS, RANGE_RULES

EA_EPOCH = date(1582, 10, 14)


class TransferServiceError(Exception):
    """Erro de validação/regra de negócio em transferências ou criação manual."""

    def __init__(self, campo: str, mensagem: str, status_code: int = 422) -> None:
        super().__init__(mensagem)
        self.campo = campo
        self.mensagem = mensagem
        self.status_code = status_code


def _valid_int(val: Any, campo: str, min_v: int, max_v: int) -> int:
    if isinstance(val, bool):
        raise TransferServiceError(campo, f"O campo '{campo}' deve ser um número inteiro.")
    try:
        parsed = int(val)
    except (TypeError, ValueError) as exc:
        raise TransferServiceError(campo, f"O campo '{campo}' deve ser um número inteiro.") from exc
    if parsed < min_v or parsed > max_v:
        raise TransferServiceError(campo, f"'{campo}' deve estar entre {min_v} e {max_v}.")
    return parsed


def _age_to_ea_birthdate(age: int) -> int:
    birth_year = max(1968, min(2000, 2014 - age))
    return (date(birth_year, 6, 15) - EA_EPOCH).days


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


def _allocate_name_id(conn: sqlite3.Connection, text: str) -> int:
    clean = text.strip()
    if not clean:
        return 0
    existing = conn.execute(
        "SELECT nameid FROM playernames WHERE name = ? COLLATE NOCASE ORDER BY nameid ASC LIMIT 1",
        (clean,),
    ).fetchone()
    if existing is not None:
        return int(existing["nameid"])

    pool_row = conn.execute(
        "SELECT entity_id FROM id_pool WHERE entity_type = 'name' ORDER BY entity_id ASC LIMIT 1"
    ).fetchone()
    if pool_row is not None:
        name_id = int(pool_row["entity_id"])
        conn.execute(
            "DELETE FROM id_pool WHERE entity_type = 'name' AND entity_id = ?", (name_id,)
        )
    else:
        meta = conn.execute("SELECT next_custom_nameid FROM project_meta WHERE id = 1").fetchone()
        name_id = int(meta["next_custom_nameid"])
        conn.execute(
            "UPDATE project_meta SET next_custom_nameid = ? WHERE id = 1", (name_id + 1,)
        )

    conn.execute(
        """
        INSERT INTO playernames (nameid, name, commentaryid, source_table)
        VALUES (?, ?, 900000, 'editedplayernames')
        """,
        (name_id, clean),
    )
    return name_id


def _load_raw(raw_json: str | None) -> dict[str, Any]:
    try:
        parsed = json.loads(raw_json or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _mark_link_status(conn: sqlite3.Connection, teamid: int, playerid: int, new_status: str) -> None:
    row = conn.execute(
        "SELECT raw_json FROM teamplayerlinks WHERE teamid = ? AND playerid = ?",
        (teamid, playerid),
    ).fetchone()
    if row is None:
        return
    raw = _load_raw(row["raw_json"])
    if raw.get("link_status") == "added" and new_status == "updated":
        return
    raw["link_status"] = new_status
    conn.execute(
        "UPDATE teamplayerlinks SET raw_json = ? WHERE teamid = ? AND playerid = ?",
        (json.dumps(raw, ensure_ascii=False), teamid, playerid),
    )


def _clear_other_captains(
    conn: sqlite3.Connection, teamid: int, keep_playerid: int
) -> list[dict[str, Any]]:
    others = conn.execute(
        "SELECT playerid, raw_json FROM teamplayerlinks WHERE teamid = ? AND is_captain = 1 AND playerid != ?",
        (teamid, keep_playerid),
    ).fetchall()
    prev: list[dict[str, Any]] = []
    for o in others:
        oid = int(o["playerid"])
        prev.append({"playerid": oid, "raw_json": o["raw_json"] or "{}"})
        conn.execute(
            "UPDATE teamplayerlinks SET is_captain = 0 WHERE teamid = ? AND playerid = ?",
            (teamid, oid),
        )
        _mark_link_status(conn, teamid, oid, "updated")
    return prev


def suggest_free_jersey(conn: sqlite3.Connection, teamid: int, preferred: int | None = None) -> int:
    used = {
        int(r["jerseynumber"])
        for r in conn.execute(
            "SELECT jerseynumber FROM teamplayerlinks WHERE teamid = ?", (teamid,)
        ).fetchall()
    }
    if preferred is not None and 1 <= preferred <= 99 and preferred not in used:
        return preferred
    for num in range(1, 100):
        if num not in used:
            return num
    return 99


def add_player_to_club(
    conn: sqlite3.Connection,
    teamid: int,
    playerid: int,
    jerseynumber: int | None = None,
    position: int = 28,
    is_captain: bool = False,
) -> dict[str, Any]:
    if conn.execute("SELECT 1 FROM teams WHERE teamid = ?", (teamid,)).fetchone() is None:
        raise TransferServiceError("teamid", f"Clube {teamid} não encontrado.", 404)
    if conn.execute("SELECT 1 FROM players WHERE playerid = ?", (playerid,)).fetchone() is None:
        raise TransferServiceError("playerid", f"Jogador {playerid} não encontrado.", 404)

    already = conn.execute(
        "SELECT 1 FROM teamplayerlinks WHERE teamid = ? AND playerid = ?", (teamid, playerid)
    ).fetchone()
    if already is not None:
        raise TransferServiceError("playerid", "Este jogador já faz parte do elenco deste clube.", 409)

    if jerseynumber is None:
        jersey = suggest_free_jersey(conn, teamid)
    else:
        jersey = _valid_int(jerseynumber, "jerseynumber", 1, 99)
        taken = conn.execute(
            "SELECT playerid FROM teamplayerlinks WHERE teamid = ? AND jerseynumber = ?",
            (teamid, jersey),
        ).fetchone()
        if taken is not None:
            raise TransferServiceError(
                "jerseynumber",
                f"A camisa nº {jersey} já está em uso pelo jogador ID {taken['playerid']}.",
                409,
            )

    pos = _valid_int(position, "position", 0, 29)
    prev_captains = _clear_other_captains(conn, teamid, playerid) if is_captain else []

    conn.execute(
        """
        INSERT INTO teamplayerlinks (teamid, playerid, jerseynumber, position, is_captain, raw_json)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (teamid, playerid, jersey, pos, 1 if is_captain else 0, json.dumps({"link_status": "added"})),
    )
    record_undo(
        conn,
        "squad_add",
        "teamplayerlink",
        playerid,
        f"Jogador {playerid} adicionado ao clube {teamid} (camisa {jersey})",
        {"teamid": teamid, "playerid": playerid, "prev_captains": prev_captains},
    )
    _audit(
        conn,
        "vinculo_adicionado",
        "teamplayerlink",
        playerid,
        f"Jogador {playerid} adicionado ao clube {teamid} (camisa {jersey}).",
        {"teamid": teamid, "playerid": playerid, "jerseynumber": jersey, "position": pos, "is_captain": is_captain},
    )
    conn.commit()
    return {
        "added": True,
        "teamid": teamid,
        "playerid": playerid,
        "jerseynumber": jersey,
        "position": pos,
        "is_captain": bool(is_captain),
    }


def update_squad_member(
    conn: sqlite3.Connection,
    teamid: int,
    playerid: int,
    jerseynumber: int | None = None,
    position: int | None = None,
    is_captain: bool | None = None,
) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM teamplayerlinks WHERE teamid = ? AND playerid = ?",
        (teamid, playerid),
    ).fetchone()
    if row is None:
        raise TransferServiceError("playerid", "Jogador não encontrado no elenco deste clube.", 404)

    new_jersey = int(row["jerseynumber"])
    new_pos = int(row["position"])
    new_cap = bool(row["is_captain"])

    if jerseynumber is not None:
        new_jersey = _valid_int(jerseynumber, "jerseynumber", 1, 99)
        conflict = conn.execute(
            "SELECT playerid FROM teamplayerlinks WHERE teamid = ? AND jerseynumber = ? AND playerid != ?",
            (teamid, new_jersey, playerid),
        ).fetchone()
        if conflict is not None:
            raise TransferServiceError(
                "jerseynumber",
                f"A camisa nº {new_jersey} já está em uso pelo jogador ID {conflict['playerid']}.",
                409,
            )

    if position is not None:
        new_pos = _valid_int(position, "position", 0, 29)

    before_link = {
        "jerseynumber": int(row["jerseynumber"]),
        "position": int(row["position"]),
        "is_captain": int(row["is_captain"]),
        "raw_json": row["raw_json"] or "{}",
    }
    prev_captains: list[dict[str, Any]] = []
    if is_captain is not None:
        new_cap = bool(is_captain)
        if new_cap:
            prev_captains = _clear_other_captains(conn, teamid, playerid)

    conn.execute(
        """
        UPDATE teamplayerlinks
        SET jerseynumber = ?, position = ?, is_captain = ?
        WHERE teamid = ? AND playerid = ?
        """,
        (new_jersey, new_pos, 1 if new_cap else 0, teamid, playerid),
    )
    _mark_link_status(conn, teamid, playerid, "updated")
    record_undo(
        conn,
        "squad_update",
        "teamplayerlink",
        playerid,
        f"Elenco do clube {teamid}: jogador {playerid} (nº {new_jersey}{', capitão' if new_cap else ''})",
        {
            "teamid": teamid,
            "playerid": playerid,
            "before": before_link,
            "prev_captains": prev_captains,
        },
    )
    _audit(
        conn,
        "edicao_elenco",
        "teamplayerlink",
        playerid,
        f"Elenco do clube {teamid}: jogador {playerid} atualizado (nº {new_jersey}).",
        {"teamid": teamid, "playerid": playerid, "jerseynumber": new_jersey, "position": new_pos, "is_captain": new_cap},
    )
    conn.commit()
    return {
        "updated": True,
        "teamid": teamid,
        "playerid": playerid,
        "jerseynumber": new_jersey,
        "position": new_pos,
        "is_captain": new_cap,
    }


def remove_player_from_club(conn: sqlite3.Connection, teamid: int, playerid: int) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM teamplayerlinks WHERE teamid = ? AND playerid = ?",
        (teamid, playerid),
    ).fetchone()
    if row is None:
        raise TransferServiceError("playerid", "Vínculo não encontrado.", 404)

    link_snapshot = dict(row)
    conn.execute("DELETE FROM teamplayerlinks WHERE teamid = ? AND playerid = ?", (teamid, playerid))
    record_undo(
        conn,
        "squad_remove",
        "teamplayerlink",
        playerid,
        f"Jogador {playerid} liberado do clube {teamid}",
        {"link": link_snapshot},
    )
    _audit(
        conn,
        "remocao_vinculo",
        "teamplayerlink",
        playerid,
        f"Jogador {playerid} liberado do clube {teamid}.",
        {"teamid": teamid, "playerid": playerid},
    )
    conn.commit()
    return {"removed": True, "teamid": teamid, "playerid": playerid}


def transfer_player(
    conn: sqlite3.Connection,
    playerid: int,
    to_teamid: int,
    from_teamid: int | None = None,
    jerseynumber: int | None = None,
    position: int = 28,
    is_captain: bool = False,
) -> dict[str, Any]:
    if conn.execute("SELECT 1 FROM teams WHERE teamid = ?", (to_teamid,)).fetchone() is None:
        raise TransferServiceError("to_teamid", f"Clube de destino {to_teamid} não encontrado.", 404)
    if conn.execute("SELECT 1 FROM players WHERE playerid = ?", (playerid,)).fetchone() is None:
        raise TransferServiceError("playerid", f"Jogador {playerid} não encontrado.", 404)
    if from_teamid is not None and from_teamid == to_teamid:
        raise TransferServiceError("to_teamid", "Escolha um clube de destino diferente do atual.")

    removed_from: int | None = None
    removed_source_link: dict[str, Any] | None = None
    if from_teamid is not None:
        exists_src = conn.execute(
            "SELECT * FROM teamplayerlinks WHERE teamid = ? AND playerid = ?",
            (from_teamid, playerid),
        ).fetchone()
        if exists_src is not None:
            removed_source_link = dict(exists_src)
            conn.execute(
                "DELETE FROM teamplayerlinks WHERE teamid = ? AND playerid = ?",
                (from_teamid, playerid),
            )
            _audit(
                conn,
                "remocao_vinculo",
                "teamplayerlink",
                playerid,
                f"Jogador {playerid} transferido do clube {from_teamid}.",
                {"teamid": from_teamid, "playerid": playerid},
            )
            removed_from = from_teamid

    already_dest = conn.execute(
        "SELECT 1 FROM teamplayerlinks WHERE teamid = ? AND playerid = ?",
        (to_teamid, playerid),
    ).fetchone()
    if already_dest is not None:
        if removed_source_link is not None:
            record_undo(
                conn,
                "transfer",
                "player",
                playerid,
                f"Transferência do jogador {playerid} (origem {removed_from} → destino {to_teamid})",
                {
                    "playerid": playerid,
                    "to_teamid": to_teamid,
                    "added_dest": False,
                    "removed_source_link": removed_source_link,
                    "prev_dest_captains": [],
                },
            )
        conn.commit()
        return {
            "transferred": True,
            "playerid": playerid,
            "from_teamid": removed_from,
            "to_teamid": to_teamid,
            "jerseynumber": None,
            "note": "Jogador já estava no clube de destino.",
        }

    jersey = suggest_free_jersey(conn, to_teamid, jerseynumber)
    pos = _valid_int(position, "position", 0, 29)
    prev_dest_captains = _clear_other_captains(conn, to_teamid, playerid) if is_captain else []

    conn.execute(
        """
        INSERT INTO teamplayerlinks (teamid, playerid, jerseynumber, position, is_captain, raw_json)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (to_teamid, playerid, jersey, pos, 1 if is_captain else 0, json.dumps({"link_status": "added"})),
    )
    record_undo(
        conn,
        "transfer",
        "player",
        playerid,
        f"Jogador {playerid} transferido para clube {to_teamid} (camisa {jersey})",
        {
            "playerid": playerid,
            "to_teamid": to_teamid,
            "added_dest": True,
            "removed_source_link": removed_source_link,
            "prev_dest_captains": prev_dest_captains,
        },
    )
    _audit(
        conn,
        "transferencia_jogador",
        "player",
        playerid,
        f"Jogador {playerid} transferido para o clube {to_teamid} (camisa {jersey}).",
        {"from_teamid": removed_from, "to_teamid": to_teamid, "jerseynumber": jersey, "position": pos},
    )
    conn.commit()
    return {
        "transferred": True,
        "playerid": playerid,
        "from_teamid": removed_from,
        "to_teamid": to_teamid,
        "jerseynumber": jersey,
    }


def create_manual_player(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    firstname = str(payload.get("firstname") or "").strip()
    lastname = str(payload.get("lastname") or "").strip()
    commonname = str(payload.get("commonname") or "").strip()
    if not firstname and not lastname and not commonname:
        raise TransferServiceError("firstname", "Informe pelo menos nome, sobrenome ou apelido.")

    nationality = _valid_int(payload.get("nationality", 54), "nationality", 1, 9999)
    if conn.execute("SELECT 1 FROM nations WHERE nationid = ?", (nationality,)).fetchone() is None:
        raise TransferServiceError("nationality", f"Nação {nationality} não encontrada.")

    age = _valid_int(payload.get("idade", 21), "idade", 15, 42)
    ovr = _valid_int(payload.get("overallrating", 70), "overallrating", 1, 99)
    pot = _valid_int(payload.get("potential", max(ovr, 78)), "potential", 1, 99)
    pos = _valid_int(payload.get("preferredposition1", 25), "preferredposition1", 0, 27)
    height = _valid_int(payload.get("height", 180), "height", 150, 210)
    weight = _valid_int(payload.get("weight", 75), "weight", 50, 120)
    foot = _valid_int(payload.get("preferredfoot", 1), "preferredfoot", 1, 2)
    weakfoot = _valid_int(payload.get("weakfootabilitytypecode", 3), "weakfootabilitytypecode", 1, 5)
    skills = _valid_int(payload.get("skillmoves", 2), "skillmoves", 0, 4)
    contract = _valid_int(payload.get("contractvaliduntil", 2018), "contractvaliduntil", 2013, 2030)

    player_id = allocate_player_id(conn)
    fn_id = _allocate_name_id(conn, firstname or commonname)
    ln_id = _allocate_name_id(conn, lastname or commonname or firstname)
    cn_id = _allocate_name_id(conn, commonname) if commonname else 0
    jn_id = cn_id or ln_id

    # Preenche atributos base coerentes com OVR (sobrescrevendo o que usuário enviou)
    attrs: dict[str, int] = {}
    for col in ATTRIBUTE_COLUMNS:
        default_val = max(15, min(99, ovr - 45)) if col.startswith("gk") and pos != 0 else max(25, min(99, ovr - 2))
        if col in payload and payload[col] not in (None, ""):
            min_v, max_v, _msg = RANGE_RULES[col]
            attrs[col] = _valid_int(payload[col], col, min_v, max_v)
        else:
            attrs[col] = default_val

    col_names = [
        "playerid", "firstnameid", "lastnameid", "commonnameid", "playerjerseynameid",
        "nationality", "birthdate", "height", "weight", "preferredfoot",
        "weakfootabilitytypecode", "skillmoves", "preferredposition1",
        "preferredposition2", "preferredposition3", "preferredposition4",
        "overallrating", "potential", "internationalrep",
        *ATTRIBUTE_COLUMNS,
        "headassetid", "headclasscode", "hairtypecode", "contractvaliduntil",
        "is_custom", "is_modified", "raw_json",
    ]
    values = [
        player_id, fn_id, ln_id, cn_id, jn_id,
        nationality, _age_to_ea_birthdate(age), height, weight, foot,
        weakfoot, skills, pos, -1, -1, -1,
        ovr, pot, 1,
        *[attrs[c] for c in ATTRIBUTE_COLUMNS],
        0, 0, 0, contract,
        1, 1, json.dumps({"created_by": "manual"}, ensure_ascii=False),
    ]
    placeholders = ", ".join(["?"] * len(col_names))
    conn.execute(
        f"INSERT INTO players ({', '.join(col_names)}) VALUES ({placeholders})",
        values,
    )

    teamid_raw = payload.get("teamid")
    linked_team: int | None = None
    linked_jersey: int | None = None
    if teamid_raw not in (None, "", 0):
        tid = _valid_int(teamid_raw, "teamid", 1, 999999)
        if conn.execute("SELECT 1 FROM teams WHERE teamid = ?", (tid,)).fetchone() is None:
            raise TransferServiceError("teamid", f"Clube {tid} não encontrado.")
        j_raw = payload.get("jerseynumber")
        linked_jersey = suggest_free_jersey(conn, tid, int(j_raw) if j_raw not in (None, "") else None)
        conn.execute(
            """
            INSERT INTO teamplayerlinks (teamid, playerid, jerseynumber, position, is_captain, raw_json)
            VALUES (?, ?, ?, 28, 0, ?)
            """,
            (tid, player_id, linked_jersey, json.dumps({"link_status": "added"})),
        )
        linked_team = tid

    display = commonname or f"{firstname} {lastname}".strip()
    record_undo(
        conn,
        "player_create",
        "player",
        player_id,
        f"Jogador manual '{display}' criado (ID {player_id})",
        {"playerid": player_id},
    )
    _audit(
        conn,
        "criacao_jogador_manual",
        "player",
        player_id,
        f"Jogador manual '{display}' criado (ID {player_id}, OVR {ovr}).",
        {"teamid": linked_team, "jerseynumber": linked_jersey},
    )
    conn.commit()
    return {
        "playerid": player_id,
        "nome_completo": display,
        "overallrating": ovr,
        "potential": pot,
        "teamid": linked_team,
        "jerseynumber": linked_jersey,
    }


def duplicate_player(
    conn: sqlite3.Connection,
    source_playerid: int,
    new_commonname: str | None = None,
    target_teamid: int | None = None,
    copy_club: bool = True,
) -> dict[str, Any]:
    src = conn.execute("SELECT * FROM players WHERE playerid = ?", (source_playerid,)).fetchone()
    if src is None:
        raise TransferServiceError("playerid", f"Jogador origem {source_playerid} não encontrado.", 404)

    sd = dict(src)
    new_id = allocate_player_id(conn)

    # Resolve nome do clone
    orig_fn = conn.execute("SELECT name FROM playernames WHERE nameid = ?", (sd["firstnameid"],)).fetchone()
    orig_ln = conn.execute("SELECT name FROM playernames WHERE nameid = ?", (sd["lastnameid"],)).fetchone()
    orig_cn = conn.execute("SELECT name FROM playernames WHERE nameid = ?", (sd["commonnameid"],)).fetchone()
    base_display = (
        (orig_cn["name"] if orig_cn else "")
        or f"{orig_fn['name'] if orig_fn else ''} {orig_ln['name'] if orig_ln else ''}".strip()
        or f"Jogador {source_playerid}"
    )

    if new_commonname and new_commonname.strip():
        clean_cn = new_commonname.strip()
        cn_id = _allocate_name_id(conn, clean_cn)
        sd["commonnameid"] = cn_id
        sd["playerjerseynameid"] = cn_id
        display_name = clean_cn
    else:
        copy_label = f"{base_display} II"
        cn_id = _allocate_name_id(conn, copy_label)
        sd["commonnameid"] = cn_id
        sd["playerjerseynameid"] = cn_id
        display_name = copy_label

    raw_obj = _load_raw(sd.get("raw_json"))
    raw_obj["created_by"] = f"clone:{source_playerid}"

    sd["playerid"] = new_id
    sd["is_custom"] = 1
    sd["is_modified"] = 1
    sd["raw_json"] = json.dumps(raw_obj, ensure_ascii=False)

    cols = list(sd.keys())
    placeholders = ", ".join(["?"] * len(cols))
    conn.execute(
        f"INSERT INTO players ({', '.join(cols)}) VALUES ({placeholders})",
        [sd[c] for c in cols],
    )

    # Vincula ao clube informado ou copia o clube principal do jogador original
    dest_team = target_teamid
    if dest_team is None and copy_club:
        orig_link = conn.execute(
            "SELECT teamid FROM teamplayerlinks WHERE playerid = ? ORDER BY artificialkey ASC LIMIT 1",
            (source_playerid,),
        ).fetchone()
        if orig_link is not None:
            dest_team = int(orig_link["teamid"])

    linked_jersey: int | None = None
    if dest_team is not None and conn.execute("SELECT 1 FROM teams WHERE teamid = ?", (dest_team,)).fetchone():
        linked_jersey = suggest_free_jersey(conn, dest_team)
        conn.execute(
            """
            INSERT INTO teamplayerlinks (teamid, playerid, jerseynumber, position, is_captain, raw_json)
            VALUES (?, ?, ?, 28, 0, ?)
            """,
            (dest_team, new_id, linked_jersey, json.dumps({"link_status": "added"})),
        )
    else:
        dest_team = None

    record_undo(
        conn,
        "player_create",
        "player",
        new_id,
        f"Jogador '{display_name}' clonado de ID {source_playerid}",
        {"playerid": new_id},
    )
    _audit(
        conn,
        "duplicacao_jogador",
        "player",
        new_id,
        f"Jogador {source_playerid} duplicado como '{display_name}' (ID {new_id}).",
        {"origem_playerid": source_playerid, "teamid": dest_team, "jerseynumber": linked_jersey},
    )
    conn.commit()
    return {
        "playerid": new_id,
        "origem_playerid": source_playerid,
        "nome_completo": display_name,
        "overallrating": int(sd["overallrating"]),
        "teamid": dest_team,
        "jerseynumber": linked_jersey,
    }
