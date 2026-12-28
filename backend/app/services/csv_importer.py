"""Importador em massa de jogadores via CSV com preview (dry-run) e transação única.

Características:
  - Detecta automaticamente encoding (utf-8-sig, utf-8, latin-1) e delimitador (',', ';', '\\t').
  - Reutiliza exatamente as constantes e `validate_player_patch` de `validator.py`.
  - Aloca `playerid` do `id_pool` (ou `next_custom_playerid` a partir de 250000).
  - Reutiliza ou cria registros em `playernames` (firstname, lastname, commonname).
  - Campos ausentes usam geração procedural (`player_generator`) ou defaults seguros.
  - Grava `"created_by": "csv_import"` em `raw_json` (sem alterar `schema.sql`) e registra
    cada criação em `audit_log` com `action = "criacao_jogador_csv"`.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from typing import Any

from backend.app.db.init_db import allocate_player_id
from backend.app.services.player_generator import (
    _resolve_nation_id,
    age_to_ea_birthdate,
    generate_player,
)
from backend.app.services.validator import (
    ATTRIBUTE_COLUMNS,
    EDITABLE_PLAYER_COLUMNS,
    validate_player_patch,
)

# Campos virtuais (texto) aceitos no mapeamento CSV além das colunas numéricas do schema
EXTRA_MAPPING_FIELDS: frozenset[str] = frozenset(
    {
        "firstname",
        "lastname",
        "commonname",
        "nacionalidade",
        "idade",
    }
)


def decode_csv_bytes(raw: bytes) -> tuple[str, str]:
    """Decodifica bytes de CSV testando UTF-8 (com BOM) e fallback para Latin-1."""
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace"), "latin-1"


def detect_delimiter(sample_text: str) -> str:
    """Detecta delimitador entre vírgula, ponto-e-vírgula e tabulação."""
    first_lines = "\n".join(sample_text.splitlines()[:5])
    try:
        dialect = csv.Sniffer().sniff(first_lines, delimiters=",;\t")
        return dialect.delimiter
    except csv.Error:
        counts = {",": first_lines.count(","), ";": first_lines.count(";"), "\t": first_lines.count("\t")}
        return max(counts, key=counts.get)


def _get_or_create_name_id(
    conn: sqlite3.Connection,
    name: str,
    name_cache: dict[str, int],
) -> int:
    """Reutiliza `nameid` existente em `playernames` (case-insensitive) ou cria um novo."""
    clean = name.strip()
    if not clean:
        return 0

    key = clean.lower()
    if key in name_cache:
        return name_cache[key]

    row = conn.execute(
        "SELECT nameid FROM playernames WHERE LOWER(name) = ? LIMIT 1",
        (key,),
    ).fetchone()
    if row is not None:
        nid = int(row["nameid"])
        name_cache[key] = nid
        return nid

    # Tenta reusar um nameid livre do pool
    pool_row = conn.execute(
        "SELECT entity_id FROM id_pool WHERE entity_type = 'name' ORDER BY entity_id ASC LIMIT 1"
    ).fetchone()
    if pool_row is not None:
        nid = int(pool_row["entity_id"])
        conn.execute(
            "DELETE FROM id_pool WHERE entity_type = 'name' AND entity_id = ?",
            (nid,),
        )
    else:
        meta = conn.execute(
            "SELECT next_custom_nameid FROM project_meta WHERE id = 1"
        ).fetchone()
        nid = int(meta["next_custom_nameid"])
        conn.execute(
            "UPDATE project_meta SET next_custom_nameid = ?, updated_at = datetime('now') WHERE id = 1",
            (nid + 1,),
        )

    conn.execute(
        """
        INSERT INTO playernames (nameid, name, commentaryid, source_table)
        VALUES (?, ?, 900000, 'editedplayernames')
        """,
        (nid, clean),
    )
    name_cache[key] = nid
    return nid


def _parse_int_field(val: str, campo: str) -> tuple[int | None, str | None]:
    clean = val.strip()
    if clean == "":
        return None, None
    try:
        return int(float(clean.replace(",", "."))), None
    except ValueError:
        return None, f"Valor '{clean}' não é um número inteiro válido para '{campo}'."


def _convert_row(
    raw_row: dict[str, str],
    mapping: dict[str, str],
    line_num: int,
    conn: sqlite3.Connection,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Converte uma linha bruta de CSV em dicionário pronto para validação e inserção."""
    erros: list[dict[str, Any]] = []
    mapped: dict[str, str] = {}

    for csv_col, schema_field in mapping.items():
        if schema_field not in EDITABLE_PLAYER_COLUMNS and schema_field not in EXTRA_MAPPING_FIELDS:
            erros.append(
                {
                    "linha": line_num,
                    "campo": schema_field,
                    "mensagem": f"Campo de destino '{schema_field}' não é suportado no mapeamento.",
                }
            )
            continue
        if csv_col in raw_row and raw_row[csv_col] is not None:
            mapped[schema_field] = str(raw_row[csv_col]).strip()

    if erros:
        return None, erros

    # Resolve nome
    firstname = mapped.get("firstname", "").strip()
    lastname = mapped.get("lastname", "").strip()
    commonname = mapped.get("commonname", "").strip()

    if not firstname and not lastname and not commonname:
        erros.append(
            {
                "linha": line_num,
                "campo": "firstname",
                "mensagem": "Informe pelo menos 'firstname', 'lastname' ou 'commonname'.",
            }
        )
        return None, erros

    # Resolve nacionalidade (aceita ID ou nome do país)
    nat_raw = mapped.get("nationality") or mapped.get("nacionalidade") or "54"
    nat_id, nat_name = _resolve_nation_id(nat_raw, conn)

    # Resolve idade / birthdate
    idade_val: int | None = None
    if "idade" in mapped and mapped["idade"] != "":
        idade_val, err = _parse_int_field(mapped["idade"], "idade")
        if err:
            erros.append({"linha": line_num, "campo": "idade", "mensagem": err})
            return None, erros

    # Parseia campos numéricos explícitos presentes no CSV
    explicit_nums: dict[str, int] = {}
    for campo in EDITABLE_PLAYER_COLUMNS:
        if campo in ("nationality",):
            continue
        if campo in mapped and mapped[campo] != "":
            parsed, err = _parse_int_field(mapped[campo], campo)
            if err:
                erros.append({"linha": line_num, "campo": campo, "mensagem": err})
            elif parsed is not None:
                explicit_nums[campo] = parsed

    if erros:
        return None, erros

    # Posição default se ausente (25 = ST)
    posicao = explicit_nums.get("preferredposition1", 25)
    if not (0 <= posicao <= 27):
        erros.append(
            {
                "linha": line_num,
                "campo": "preferredposition1",
                "mensagem": "Posição principal deve estar entre 0 e 27.",
            }
        )
        return None, erros

    # Gera base procedural coerente para preencher campos ausentes (overall/potential/atributos)
    base_overall = explicit_nums.get("overallrating")
    base_potential = explicit_nums.get("potential")
    nivel = "promessa" if (base_overall is not None and base_overall <= 72) else (
        "estrela" if (base_overall is not None and base_overall >= 82) else "rotacao"
    )
    generated = generate_player(
        nacionalidade=nat_id,
        posicao=posicao,
        idade=idade_val,
        nivel=nivel,
        overall_override=base_overall,
        potential_override=base_potential,
        conn=conn,
    )

    # Sobrepõe com todos os valores fornecidos no CSV
    patch_to_validate: dict[str, Any] = {
        "nationality": nat_id,
        "birthdate": explicit_nums.get("birthdate", age_to_ea_birthdate(idade_val) if idade_val is not None else generated["birthdate"]),
        "height": explicit_nums.get("height", generated["height"]),
        "weight": explicit_nums.get("weight", generated["weight"]),
        "preferredfoot": explicit_nums.get("preferredfoot", generated["preferredfoot"]),
        "weakfootabilitytypecode": explicit_nums.get("weakfootabilitytypecode", generated["weakfootabilitytypecode"]),
        "skillmoves": explicit_nums.get("skillmoves", generated["skillmoves"]),
        "preferredposition1": posicao,
        "preferredposition2": explicit_nums.get("preferredposition2", -1),
        "preferredposition3": explicit_nums.get("preferredposition3", -1),
        "preferredposition4": explicit_nums.get("preferredposition4", -1),
        "overallrating": explicit_nums.get("overallrating", generated["overallrating"]),
        "potential": explicit_nums.get("potential", generated["potential"]),
        "internationalrep": explicit_nums.get("internationalrep", generated["internationalrep"]),
        "headassetid": explicit_nums.get("headassetid", 0),
        "headclasscode": explicit_nums.get("headclasscode", 0),
        "hairtypecode": explicit_nums.get("hairtypecode", generated["hairtypecode"]),
        "contractvaliduntil": explicit_nums.get("contractvaliduntil", generated["contractvaliduntil"]),
    }
    for attr in ATTRIBUTE_COLUMNS:
        patch_to_validate[attr] = explicit_nums.get(attr, generated[attr])

    # Reutiliza exatamente as regras de validação do validator.py
    validation_errors = validate_player_patch(patch_to_validate)
    if validation_errors:
        for ve in validation_errors:
            erros.append(
                {
                    "linha": line_num,
                    "campo": ve["campo"],
                    "mensagem": ve["mensagem"],
                }
            )
        return None, erros

    return {
        "firstname": firstname or (commonname if not lastname else ""),
        "lastname": lastname,
        "commonname": commonname,
        "nome_completo": commonname or f"{firstname} {lastname}".strip(),
        "nacionalidade_nome": nat_name or str(nat_id),
        **patch_to_validate,
    }, []


def _insert_player_record(
    conn: sqlite3.Connection,
    player_data: dict[str, Any],
    name_cache: dict[str, int],
    created_by: str,
    audit_action: str,
) -> int:
    """Insere um jogador completo em `players` + `playernames` + `audit_log`."""
    nat_id = int(player_data["nationality"])
    conn.execute(
        "INSERT OR IGNORE INTO nations (nationid, nationname) VALUES (?, ?)",
        (nat_id, str(player_data.get("nacionalidade_nome") or f"Nação {nat_id}")),
    )

    fn_id = _get_or_create_name_id(conn, str(player_data.get("firstname", "")), name_cache)
    ln_id = _get_or_create_name_id(conn, str(player_data.get("lastname", "")), name_cache)
    cn_id = _get_or_create_name_id(conn, str(player_data.get("commonname", "")), name_cache)
    jersey_id = cn_id or ln_id or fn_id

    pid = allocate_player_id(conn)
    raw_meta = json.dumps({"created_by": created_by}, ensure_ascii=False)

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
        "is_custom",
        "is_modified",
        "raw_json",
    ]
    placeholders = ", ".join(["?"] * len(typed_cols))
    col_sql = ", ".join(typed_cols)

    values: list[Any] = [
        pid,
        fn_id,
        ln_id,
        cn_id,
        jersey_id,
        nat_id,
        int(player_data["birthdate"]),
        int(player_data["height"]),
        int(player_data["weight"]),
        int(player_data["preferredfoot"]),
        int(player_data["weakfootabilitytypecode"]),
        int(player_data["skillmoves"]),
        int(player_data["preferredposition1"]),
        int(player_data["preferredposition2"]),
        int(player_data["preferredposition3"]),
        int(player_data["preferredposition4"]),
        int(player_data["overallrating"]),
        int(player_data["potential"]),
        int(player_data["internationalrep"]),
        *[int(player_data[attr]) for attr in ATTRIBUTE_COLUMNS],
        int(player_data["headassetid"]),
        int(player_data["headclasscode"]),
        int(player_data["hairtypecode"]),
        int(player_data["contractvaliduntil"]),
        1,  # is_custom
        1,  # is_modified
        raw_meta,
    ]
    conn.execute(f"INSERT INTO players ({col_sql}) VALUES ({placeholders})", values)

    nome_exib = str(player_data.get("nome_completo") or f"Jogador {pid}")
    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, entity_id, message, details_json)
        VALUES (?, 'player', ?, ?, ?)
        """,
        (
            audit_action,
            pid,
            f"Jogador '{nome_exib}' criado ({created_by}).",
            json.dumps(
                {
                    "created_by": created_by,
                    "overallrating": int(player_data["overallrating"]),
                    "potential": int(player_data["potential"]),
                    "preferredposition1": int(player_data["preferredposition1"]),
                },
                ensure_ascii=False,
            ),
        ),
    )
    return pid


def preview_csv(
    raw_bytes: bytes,
    mapping: dict[str, str],
    conn: sqlite3.Connection,
) -> dict[str, Any]:
    """Executa dry-run do CSV sem gravar nada no banco do projeto."""
    text, encoding = decode_csv_bytes(raw_bytes)
    delimiter = detect_delimiter(text)
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)

    total_linhas = 0
    preview_items: list[dict[str, Any]] = []
    erros: list[dict[str, Any]] = []

    for line_num, raw_row in enumerate(reader, start=2):  # linha 1 = cabeçalho
        total_linhas += 1
        converted, row_errors = _convert_row(raw_row, mapping, line_num, conn)
        if row_errors:
            erros.extend(row_errors)
        elif converted is not None and len(preview_items) < 10:
            preview_items.append(converted)

    return {
        "total_linhas": total_linhas,
        "encoding": encoding,
        "delimitador": delimiter,
        "preview": preview_items,
        "erros": erros[:20],
        "total_erros": len(erros),
    }


def import_csv(
    raw_bytes: bytes,
    mapping: dict[str, str],
    conn: sqlite3.Connection,
) -> dict[str, Any]:
    """Importa jogadores de um CSV em transação única (500+ linhas em < 5s)."""
    text, _encoding = decode_csv_bytes(raw_bytes)
    delimiter = detect_delimiter(text)
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)

    total_linhas = 0
    criados = 0
    ignorados = 0
    erros: list[dict[str, Any]] = []
    name_cache: dict[str, int] = {}

    conn.execute("BEGIN")
    try:
        for line_num, raw_row in enumerate(reader, start=2):
            total_linhas += 1
            converted, row_errors = _convert_row(raw_row, mapping, line_num, conn)
            if row_errors or converted is None:
                ignorados += 1
                erros.extend(row_errors)
                continue

            _insert_player_record(
                conn=conn,
                player_data=converted,
                name_cache=name_cache,
                created_by="csv_import",
                audit_action="criacao_jogador_csv",
            )
            criados += 1

        conn.execute("UPDATE project_meta SET updated_at = datetime('now') WHERE id = 1")
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return {
        "total_linhas": total_linhas,
        "criados": criados,
        "ignorados": ignorados,
        "erros": erros,
    }


def commit_generated_batch(
    players: list[dict[str, Any]],
    conn: sqlite3.Connection,
) -> dict[str, Any]:
    """Grava uma lista de jogadores gerados proceduralmente em transação única."""
    criados: list[int] = []
    ignorados = 0
    erros: list[dict[str, Any]] = []
    name_cache: dict[str, int] = {}

    conn.execute("BEGIN")
    try:
        for idx, item in enumerate(players, start=1):
            patch_check = {k: item[k] for k in EDITABLE_PLAYER_COLUMNS if k in item}
            val_errors = validate_player_patch(patch_check)
            if val_errors:
                ignorados += 1
                for ve in val_errors:
                    erros.append({"linha": idx, "campo": ve["campo"], "mensagem": ve["mensagem"]})
                continue

            pid = _insert_player_record(
                conn=conn,
                player_data=item,
                name_cache=name_cache,
                created_by="player_generator",
                audit_action="criacao_jogador_procedural",
            )
            criados.append(pid)

        conn.execute("UPDATE project_meta SET updated_at = datetime('now') WHERE id = 1")
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return {
        "total_recebidos": len(players),
        "criados": len(criados),
        "ignorados": ignorados,
        "playerids": criados,
        "erros": erros,
    }
