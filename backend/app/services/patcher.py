"""Gerador de diff e aplicador de patch seguro (SQLite isolado -> fifa_ng_db.db).

Regras de segurança:
  - Nunca reimplementa Huffman/CRC: toda serialização passa por `t3db_bridge.apply_batch`.
  - Bloqueia aplicação se `validate_project` apontar erros críticos.
  - Cria backup verificado por SHA-256 antes de substituir `fifa_ng_db.db`.
  - Executa read-back de verificação no arquivo temporário antes da troca atômica.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.app.core.safety import (
    SafetyError,
    apply_gfx_with_backup,
    apply_lang_with_backup,
    archive_and_clear_squad_files,
    atomic_replace_file,
    create_backup,
    detect_documents_fifa_dir,
    find_bh_files,
    list_squad_files,
    sha256_file,
)
from backend.app.services.clubs_service import ensure_club_tables
from backend.app.services.fifa14_assets import (
    PROJECTS_DIR,
    SAFE_PROJECT_ID,
    find_game_dir,
    invalidate_game_index_cache,
)
from backend.app.services.gfx_exporter import (
    GfxExportError,
    _scan_bh_files,
    collect_pending_gfx_ops,
    mark_gfx_exported,
    render_gfx_files,
    strip_conflicting_bh_entries,
)
from backend.app.services.lang_service import (
    LangServiceError,
    clear_applied_lang_overrides,
    collect_pending_lang_batches,
    serialize_lang_batch,
)
from backend.app.services.world_service import TACTIC_FIELDS, ensure_world_tables
from backend.app.services.t3db_bridge import T3DBError, apply_batch, read_table
from backend.app.services.validator import ATTRIBUTE_COLUMNS, validate_project

INTERNAL_PLAYER_FIELDS = {"is_custom", "is_modified", "raw_json", "created_by"}
PLAYER_EXPORT_COLUMNS = (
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
)

TEAM_EXPORT_COLUMNS = (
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
)


class PatcherError(RuntimeError):
    """Erro durante análise de diff, exportação ou aplicação do patch."""

    def __init__(self, mensagem: str, status_code: int = 422) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_code = status_code


def _safe_scalar(val: Any) -> int | str | None:
    """Converte apenas escalares aceitos pela lib `fifa-t3db` (`number` ou `string`)."""
    if isinstance(val, bool):
        return int(val)
    if isinstance(val, (int, float, str)):
        return val
    return None


def _clean_record(row_dict: dict[str, Any], exclude: set[str] | None = None) -> dict[str, int | str]:
    skip = exclude or set()
    cleaned: dict[str, int | str] = {}
    for k, v in row_dict.items():
        if k in skip:
            continue
        scalar = _safe_scalar(v)
        if scalar is not None:
            cleaned[k] = scalar
    return cleaned


def _get_meta(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM project_meta WHERE id = 1").fetchone()
    if row is None:
        raise PatcherError("Metadados do projeto não encontrados (project_meta).")
    return dict(row)


def _parse_json_obj(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, json.JSONDecodeError):
        return {}


def _read_meta_schema(meta_xml: Path) -> dict[str, dict[str, Any]]:
    """Lê campos, tipos, limites e chaves primárias de `fifa_ng_db-meta.xml`."""
    if not meta_xml.is_file():
        return {}
    try:
        tree = ET.parse(meta_xml)
    except (ET.ParseError, OSError):
        return {}
    root = tree.getroot()
    schema: dict[str, dict[str, Any]] = {}
    for tbl in root.findall(".//table"):
        tname = (tbl.attrib.get("name") or "").strip().lower()
        if not tname:
            continue
        fields: dict[str, dict[str, Any]] = {}
        keys: list[str] = []
        for fld in tbl.findall(".//field"):
            fname = (fld.attrib.get("name") or "").strip()
            if not fname:
                continue
            fl = fname.lower()
            ftype = (fld.attrib.get("type") or "").strip().upper()
            is_key = any(
                str(fld.attrib.get(k) or "").strip().lower() in ("1", "true", "yes")
                for k in ("key", "primarykey", "isprimarykey")
            )
            low_val: int | None = None
            high_val: int | None = None
            try:
                if fld.attrib.get("rangelow") is not None:
                    low_val = int(float(fld.attrib["rangelow"]))
            except ValueError:
                pass
            try:
                if fld.attrib.get("rangehigh") is not None:
                    high_val = int(float(fld.attrib["rangehigh"]))
            except ValueError:
                pass
            fields[fl] = {
                "name": fname,
                "type": ftype,
                "key": is_key,
                "rangelow": low_val,
                "rangehigh": high_val,
            }
            if is_key:
                keys.append(fname)
        schema[tname] = {"fields": fields, "keys": keys}
    return schema


def _clamp_meta_value(meta_table: dict[str, Any] | None, col: str, val: int | str) -> int | str:
    if not meta_table or isinstance(val, str):
        return val
    finfo = meta_table["fields"].get(col.lower())
    if not finfo:
        return val
    low = finfo.get("rangelow")
    high = finfo.get("rangehigh")
    if low is not None and val < low:
        val = low
    if high is not None and val > high:
        val = high
    return val


def _filter_to_meta_fields(
    record: dict[str, int | str],
    meta_table: dict[str, Any] | None,
    *,
    exclude: set[str] | None = None,
) -> dict[str, int | str]:
    skip = {s.lower() for s in (exclude or set())}
    if not meta_table or not meta_table.get("fields"):
        return {k: v for k, v in record.items() if k.lower() not in skip}
    allowed = meta_table["fields"]
    out: dict[str, int | str] = {}
    for k, v in record.items():
        kl = k.lower()
        if kl in skip or kl not in allowed:
            continue
        canon_name = allowed[kl]["name"]
        out[canon_name] = _clamp_meta_value(meta_table, kl, v)
    return out


def _fill_missing_meta_defaults(
    record: dict[str, int | str],
    meta_table: dict[str, Any] | None,
    template_raw: dict[str, Any] | None = None,
) -> dict[str, int | str]:
    out = dict(record)
    tmpl = template_raw or {}
    if not meta_table or not meta_table.get("fields"):
        for k, v in tmpl.items():
            if k not in out:
                sc = _safe_scalar(v)
                if sc is not None:
                    out[k] = sc
        return out

    for fl, finfo in meta_table["fields"].items():
        cname = finfo["name"]
        if cname in out or fl in {k.lower() for k in out}:
            continue
        if fl in tmpl:
            sc = _safe_scalar(tmpl[fl])
            if sc is not None:
                out[cname] = _clamp_meta_value(meta_table, fl, sc)
                continue
        ftype = finfo["type"]
        if "STRING" in ftype:
            out[cname] = ""
        else:
            low = finfo.get("rangelow")
            out[cname] = max(0, low) if low is not None else 0
    return out


def _pending_deletions(conn: sqlite3.Connection, action: str, last_patch_at: str | None) -> list[int]:
    if last_patch_at:
        rows = conn.execute(
            """
            SELECT DISTINCT entity_id
            FROM audit_log
            WHERE action = ? AND entity_id IS NOT NULL AND created_at > ?
            ORDER BY entity_id ASC
            """,
            (action, last_patch_at),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT DISTINCT entity_id
            FROM audit_log
            WHERE action = ? AND entity_id IS NOT NULL
            ORDER BY entity_id ASC
            """,
            (action,),
        ).fetchall()
    return [int(r["entity_id"]) for r in rows]


def _resolve_game_dir(conn: sqlite3.Connection, meta: dict[str, Any]) -> Path | None:
    game_dir = find_game_dir(conn)
    if game_dir is not None:
        return game_dir
    install_raw = str(meta.get("fifa_install_path") or "").strip()
    if install_raw:
        cand = Path(install_raw)
        if cand.is_dir() and (cand / "data").is_dir():
            return cand
    return None


def build_patch_plan(
    conn: sqlite3.Connection,
    project_id: str | None = None,
    assets_root: Path | None = None,
) -> dict[str, Any]:
    """Constrói o plano completo de diff e validações antes de gravar no jogo."""
    ensure_club_tables(conn)
    meta = _get_meta(conn)
    source_db = Path(meta["source_db_path"])
    source_meta = Path(meta["source_meta_xml"])
    last_patch_at = meta.get("last_patch_at")

    validation = validate_project(conn)
    docs_dir = detect_documents_fifa_dir()
    squad_files = list_squad_files(docs_dir)
    bh_files = find_bh_files(source_db.parent) if source_db.parent.is_dir() else []

    source_exists = source_db.is_file()
    meta_exists = source_meta.is_file()
    meta_schema = _read_meta_schema(source_meta) if meta_exists else {}
    sha256_changed = False
    if source_exists and meta.get("source_db_sha256"):
        try:
            current_hash = sha256_file(source_db)
            sha256_changed = current_hash != meta["source_db_sha256"]
        except OSError:
            sha256_changed = False

    edits: list[dict[str, Any]] = []
    preview_items: list[dict[str, Any]] = []

    # 1. Jogadores customizados novos (insert_row) e seus nomes em editedplayernames
    custom_players = conn.execute(
        "SELECT * FROM players WHERE is_custom = 1 AND is_modified = 1 ORDER BY playerid ASC"
    ).fetchall()
    referenced_name_ids: set[int] = set()
    custom_inserted_count = 0
    custom_updated_count = 0
    for p in custom_players:
        pd = dict(p)
        raw_extra = _parse_json_obj(pd.get("raw_json"))
        already_in_db = bool(raw_extra.get("patched_to_db"))
        for ncol in ("firstnameid", "lastnameid", "commonnameid", "playerjerseynameid"):
            nid = int(pd.get(ncol) or 0)
            if nid > 0:
                referenced_name_ids.add(nid)
        if already_in_db:
            values = _clean_record(
                {col: pd[col] for col in PLAYER_EXPORT_COLUMNS if col != "playerid" and col in pd}
            )
            edits.append(
                {
                    "op": "update_row",
                    "table": "players",
                    "key": {"playerid": int(pd["playerid"])},
                    "values": values,
                }
            )
            custom_updated_count += 1
            preview_items.append(
                {
                    "tipo": "jogador_editado",
                    "entidade": f"ID {pd['playerid']}",
                    "detalhe": f"Jogador atualizado (OVR {pd['overallrating']}, POT {pd['potential']})",
                }
            )
        else:
            merged = {**raw_extra, **{col: pd[col] for col in PLAYER_EXPORT_COLUMNS if col in pd}}
            values = _clean_record(merged, exclude={*INTERNAL_PLAYER_FIELDS, "patched_to_db"})
            edits.append({"op": "insert_row", "table": "players", "values": values})
            custom_inserted_count += 1
            preview_items.append(
                {
                    "tipo": "jogador_criado",
                    "entidade": f"ID {pd['playerid']}",
                    "detalhe": f"Novo jogador (OVR {pd['overallrating']}, POT {pd['potential']})",
                }
            )

    new_names_count = 0
    for nid in sorted(referenced_name_ids):
        nrow = conn.execute(
            "SELECT nameid, name, commentaryid, source_table FROM playernames WHERE nameid = ?",
            (nid,),
        ).fetchone()
        if nrow is not None and nrow["source_table"] == "editedplayernames" and (nrow["name"] or "").strip():
            edits.append(
                {
                    "op": "insert_row",
                    "table": "editedplayernames",
                    "values": {
                        "nameid": int(nrow["nameid"]),
                        "name": str(nrow["name"]),
                        "commentaryid": int(nrow["commentaryid"] or 900000),
                    },
                }
            )
            new_names_count += 1

    # 2. Jogadores existentes editados (update_row)
    edited_players = conn.execute(
        "SELECT * FROM players WHERE is_custom = 0 AND is_modified = 1 ORDER BY playerid ASC"
    ).fetchall()
    for p in edited_players:
        pd = dict(p)
        values = _clean_record(
            {col: pd[col] for col in PLAYER_EXPORT_COLUMNS if col != "playerid" and col in pd}
        )
        edits.append(
            {
                "op": "update_row",
                "table": "players",
                "key": {"playerid": int(pd["playerid"])},
                "values": values,
            }
        )
        preview_items.append(
            {
                "tipo": "jogador_editado",
                "entidade": f"ID {pd['playerid']}",
                "detalhe": f"Atributos atualizados (OVR {pd['overallrating']}, POT {pd['potential']})",
            }
        )

    # 3. Jogadores excluídos desde o último patch
    deleted_player_ids = _pending_deletions(conn, "exclusao_jogador", last_patch_at)
    # Não inclui IDs que foram recriados depois
    existing_player_ids = {
        int(r["playerid"])
        for r in conn.execute("SELECT playerid FROM players").fetchall()
    }
    deleted_player_ids = [pid for pid in deleted_player_ids if pid not in existing_player_ids]
    for pid in deleted_player_ids:
        edits.append({"op": "delete_row", "table": "players", "key": {"playerid": pid}})
        preview_items.append(
            {
                "tipo": "jogador_excluido",
                "entidade": f"ID {pid}",
                "detalhe": "Jogador removido do banco",
            }
        )

    # 4. Clubes criados/editados (lendo flags em raw_json e filtrando pelo XML quando disponível)
    team_meta = meta_schema.get("teams")
    team_rows = conn.execute("SELECT * FROM teams ORDER BY teamid ASC").fetchall()
    template_team_raw: dict[str, Any] = {}
    for tr in team_rows:
        tr_raw = _parse_json_obj(tr["raw_json"])
        if not tr_raw.get("is_custom") and tr_raw:
            template_team_raw = tr_raw
            break

    clubs_created = 0
    clubs_edited = 0
    touched_team_ids: set[int] = set()
    for t in team_rows:
        td = dict(t)
        raw_obj = _parse_json_obj(td.get("raw_json"))
        is_c = bool(raw_obj.get("is_custom")) and not bool(raw_obj.get("patched_to_db"))
        is_m = bool(raw_obj.get("is_modified"))
        if not is_m:
            continue
        tid = int(td["teamid"])
        touched_team_ids.add(tid)
        base_vals = _clean_record(
            {col: td[col] for col in TEAM_EXPORT_COLUMNS if col in td}
        )
        if is_c:
            full_vals = _fill_missing_meta_defaults(base_vals, team_meta, template_team_raw)
            filtered_vals = _filter_to_meta_fields(full_vals, team_meta)
            edits.append({"op": "insert_row", "table": "teams", "values": filtered_vals})
            clubs_created += 1
            preview_items.append(
                {
                    "tipo": "clube_criado",
                    "entidade": f"{td['teamname']} (ID {tid})",
                    "detalhe": "Novo clube adicionado",
                }
            )
        else:
            upd_vals = _filter_to_meta_fields(base_vals, team_meta, exclude={"teamid"})
            if upd_vals:
                edits.append(
                    {
                        "op": "update_row",
                        "table": "teams",
                        "key": {"teamid": tid},
                        "values": upd_vals,
                    }
                )
            clubs_edited += 1
            preview_items.append(
                {
                    "tipo": "clube_editado",
                    "entidade": f"{td['teamname']} (ID {tid})",
                    "detalhe": "Dados do clube atualizados",
                }
            )

    deleted_club_ids = _pending_deletions(conn, "exclusao_clube", last_patch_at)
    existing_team_ids = {int(t["teamid"]) for t in team_rows}
    deleted_club_ids = [tid for tid in deleted_club_ids if tid not in existing_team_ids]
    for tid in deleted_club_ids:
        edits.append({"op": "delete_row", "table": "teams", "key": {"teamid": tid}})
        preview_items.append(
            {
                "tipo": "clube_excluido",
                "entidade": f"ID {tid}",
                "detalhe": "Clube removido do banco",
            }
        )

    # 4b. Ligas criadas, editadas e excluídas (`leagues`)
    league_meta = meta_schema.get("leagues")
    league_fields = set(league_meta["fields"].keys()) if league_meta else None
    league_rows = conn.execute("SELECT * FROM leagues ORDER BY leagueid ASC").fetchall()
    template_league_raw: dict[str, Any] = {}
    for lr in league_rows:
        lr_raw = _parse_json_obj(lr["raw_json"])
        if not lr["is_custom"] and lr_raw:
            template_league_raw = lr_raw
            break

    leagues_created = 0
    leagues_edited = 0
    for lr in league_rows:
        ld = dict(lr)
        if not int(ld.get("is_modified") or 0):
            continue
        lid = int(ld["leagueid"])
        raw_obj = _parse_json_obj(ld.get("raw_json"))
        is_new_in_db = bool(ld.get("is_custom")) and not bool(raw_obj.get("patched_to_db"))

        if league_fields is not None:
            country_col = "countryid" if "countryid" in league_fields else (
                "nationid" if "nationid" in league_fields else "countryid"
            )
        else:
            country_col = "nationid" if ("nationid" in raw_obj and "countryid" not in raw_obj) else "countryid"

        raw_country = raw_obj.get(country_col)
        country_val = int(ld["nationid"]) if ld["nationid"] is not None else (
            int(raw_country) if raw_country not in (None, "") else 0
        )
        level_val = max(1, min(10, int(ld.get("level") or 1)))
        base_lg: dict[str, int | str] = {
            "leagueid": lid,
            "leaguename": str(ld.get("leaguename") or f"Liga {lid}"),
            country_col: country_val,
            "level": level_val,
        }
        if (league_fields is not None and "leagueabbr" in league_fields) or (
            league_fields is None and "leagueabbr" in raw_obj
        ):
            base_lg["leagueabbr"] = str(ld.get("leagueabbr") or "")

        if is_new_in_db:
            full_lg = _fill_missing_meta_defaults(base_lg, league_meta, template_league_raw)
            filtered_lg = _filter_to_meta_fields(full_lg, league_meta)
            edits.append({"op": "insert_row", "table": "leagues", "values": filtered_lg})
            leagues_created += 1
            preview_items.append(
                {
                    "tipo": "liga_criada",
                    "entidade": f"{ld['leaguename']} (ID {lid})",
                    "detalhe": f"Nova liga (Nível {level_val})",
                }
            )
        else:
            upd_lg = _filter_to_meta_fields(base_lg, league_meta, exclude={"leagueid"})
            if upd_lg:
                edits.append(
                    {
                        "op": "update_row",
                        "table": "leagues",
                        "key": {"leagueid": lid},
                        "values": upd_lg,
                    }
                )
            leagues_edited += 1
            preview_items.append(
                {
                    "tipo": "liga_editada",
                    "entidade": f"{ld['leaguename']} (ID {lid})",
                    "detalhe": f"Liga atualizada (Nível {level_val})",
                }
            )

    deleted_league_ids = _pending_deletions(conn, "exclusao_liga", last_patch_at)
    existing_league_ids = {int(lr["leagueid"]) for lr in league_rows}
    deleted_league_ids = [lid for lid in deleted_league_ids if lid not in existing_league_ids]
    if deleted_league_ids and source_exists and meta_exists:
        try:
            src_lg_rows = read_table(source_db, source_meta, "leagues").get("rows", [])
            src_league_ids = {int(r["leagueid"]) for r in src_lg_rows if r.get("leagueid") is not None}
            deleted_league_ids = [lid for lid in deleted_league_ids if lid in src_league_ids]
        except T3DBError:
            pass
    for lid in deleted_league_ids:
        edits.append({"op": "delete_row", "table": "leagues", "key": {"leagueid": lid}})
        preview_items.append(
            {
                "tipo": "liga_excluida",
                "entidade": f"Liga ID {lid}",
                "detalhe": "Liga removida do banco",
            }
        )

    # 4b2. Estádios, Treinadores e Formações/Táticas (`stadiums`, `managers`, `formations`)
    ensure_world_tables(conn)
    estadios_mod = 0
    st_meta = meta_schema.get("stadiums")
    st_rows = conn.execute("SELECT * FROM stadiums WHERE is_modified = 1 ORDER BY stadiumid ASC").fetchall()
    st_tpl = {}
    for srow in conn.execute("SELECT raw_json FROM stadiums WHERE is_custom = 0 LIMIT 1").fetchall():
        st_tpl = _parse_json_obj(srow["raw_json"])
    for sr in st_rows:
        sid = int(sr["stadiumid"])
        raw_obj = _parse_json_obj(sr["raw_json"])
        is_new_st = bool(sr["is_custom"]) and not bool(raw_obj.get("patched_to_db"))
        base_st: dict[str, int | str] = {
            "stadiumid": sid,
            "name": str(sr["name"]),
            "capacity": int(sr["capacity"]),
            "yearbuilt": int(sr["yearbuilt"]),
        }
        if sr["nationid"] is not None:
            if st_meta and "nationid" in st_meta["fields"] and "countrycode" not in st_meta["fields"]:
                base_st["nationid"] = int(sr["nationid"])
            else:
                base_st["countrycode"] = int(sr["nationid"])
        if is_new_st:
            full_st = _fill_missing_meta_defaults(base_st, st_meta, st_tpl)
            filt_st = _filter_to_meta_fields(full_st, st_meta)
            edits.append({"op": "insert_row", "table": "stadiums", "values": filt_st})
            preview_items.append({"tipo": "estadio_criado", "entidade": f"{sr['name']} (ID {sid})", "detalhe": f"Novo estádio ({sr['capacity']} lug.)"})
        else:
            upd_st = _filter_to_meta_fields(base_st, st_meta, exclude={"stadiumid"})
            if upd_st:
                edits.append({"op": "update_row", "table": "stadiums", "key": {"stadiumid": sid}, "values": upd_st})
            preview_items.append({"tipo": "estadio_editado", "entidade": f"{sr['name']} (ID {sid})", "detalhe": f"Estádio atualizado ({sr['capacity']} lug.)"})
        estadios_mod += 1

    treinadores_mod = 0
    mg_meta = meta_schema.get("managers")
    mg_rows = conn.execute("SELECT * FROM managers WHERE is_modified = 1 ORDER BY managerid ASC").fetchall()
    mg_tpl = {}
    for mrow in conn.execute("SELECT raw_json FROM managers WHERE is_custom = 0 LIMIT 1").fetchall():
        mg_tpl = _parse_json_obj(mrow["raw_json"])
    for mr in mg_rows:
        mid = int(mr["managerid"])
        raw_obj = _parse_json_obj(mr["raw_json"])
        is_new_mg = bool(mr["is_custom"]) and not bool(raw_obj.get("patched_to_db"))
        base_mg: dict[str, int | str] = {
            "managerid": mid,
            "firstname": str(mr["firstname"] or ""),
            "surname": str(mr["surname"] or ""),
            "commonname": str(mr["commonname"] or ""),
            "headassetid": int(mr["headassetid"] or 0),
            "suitcode": int(mr["suitcode"] or 0),
            "skintypecode": int(mr["skintypecode"] or 1),
        }
        if mr["nationality"] is not None:
            base_mg["nationality"] = int(mr["nationality"])
        if mr["teamid"] is not None:
            base_mg["teamid"] = int(mr["teamid"])
        label = (str(mr["commonname"] or "") or f"{mr['firstname']} {mr['surname']}").strip() or f"ID {mid}"
        if is_new_mg:
            full_mg = _fill_missing_meta_defaults(base_mg, mg_meta, mg_tpl)
            filt_mg = _filter_to_meta_fields(full_mg, mg_meta)
            edits.append({"op": "insert_row", "table": "managers", "values": filt_mg})
            preview_items.append({"tipo": "treinador_criado", "entidade": f"{label} (ID {mid})", "detalhe": "Novo treinador"})
        else:
            upd_mg = _filter_to_meta_fields(base_mg, mg_meta, exclude={"managerid"})
            if upd_mg:
                edits.append({"op": "update_row", "table": "managers", "key": {"managerid": mid}, "values": upd_mg})
            preview_items.append({"tipo": "treinador_editado", "entidade": f"{label} (ID {mid})", "detalhe": "Treinador atualizado"})
        treinadores_mod += 1

    formacoes_mod = 0
    fm_meta = meta_schema.get("formations")
    fm_rows = conn.execute("SELECT * FROM formations WHERE is_modified = 1 ORDER BY formationid ASC").fetchall()
    fm_tpl = {}
    for frow in conn.execute("SELECT raw_json FROM formations WHERE is_custom = 0 LIMIT 1").fetchall():
        fm_tpl = _parse_json_obj(frow["raw_json"])
    for fr in fm_rows:
        fid = int(fr["formationid"])
        raw_obj = _parse_json_obj(fr["raw_json"])
        is_new_fm = bool(fr["is_custom"]) and not bool(raw_obj.get("patched_to_db"))
        base_fm: dict[str, int | str | float] = {
            "formationid": fid,
            "formationname": str(fr["formationname"]),
            **{k: int(fr[k]) for k in TACTIC_FIELDS},
        }
        if fr["teamid"] is not None:
            base_fm["teamid"] = int(fr["teamid"])
        try:
            pos_list = json.loads(fr["positions_json"] or "[]")
            if isinstance(pos_list, list):
                for p in pos_list[:11]:
                    slot = int(p.get("slot", 0))
                    base_fm[f"offset{slot}x"] = float(p.get("x", 0.5))
                    base_fm[f"offset{slot}y"] = float(p.get("y", 0.5))
                    base_fm[f"position{slot}"] = int(p.get("position", 0))
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
        if is_new_fm:
            full_fm = _fill_missing_meta_defaults(base_fm, fm_meta, fm_tpl)
            filt_fm = _filter_to_meta_fields(full_fm, fm_meta)
            edits.append({"op": "insert_row", "table": "formations", "values": filt_fm})
            preview_items.append({"tipo": "formacao_criada", "entidade": f"{fr['formationname']} (ID {fid})", "detalhe": "Nova formação/tática"})
        else:
            upd_fm = _filter_to_meta_fields(base_fm, fm_meta, exclude={"formationid"})
            if upd_fm:
                edits.append({"op": "update_row", "table": "formations", "key": {"formationid": fid}, "values": upd_fm})
            preview_items.append({"tipo": "formacao_editada", "entidade": f"{fr['formationname']} (ID {fid})", "detalhe": "Formação/tática atualizada"})
        formacoes_mod += 1

    # 4c. Vínculos Liga <-> Clube (`leagueteamlinks`) quando clubes ou ligas mudaram
    league_team_changes = 0
    if source_exists and meta_exists and (touched_team_ids or deleted_club_ids or deleted_league_ids):
        ltl_meta = meta_schema.get("leagueteamlinks")
        if ltl_meta is not None or not meta_schema:
            try:
                src_ltl_rows = read_table(source_db, source_meta, "leagueteamlinks").get("rows", [])
            except T3DBError:
                src_ltl_rows = []
            if src_ltl_rows or touched_team_ids:
                ltl_keys = ltl_meta["keys"] if (ltl_meta and ltl_meta.get("keys")) else []
                template_ltl = _clean_record(src_ltl_rows[0]) if src_ltl_rows else {}
                max_akey = max(
                    (
                        int(r["artificialkey"])
                        for r in src_ltl_rows
                        if r.get("artificialkey") is not None
                    ),
                    default=0,
                )

                def _ltl_key_for(row_dict: dict[str, Any]) -> dict[str, int | str]:
                    if ltl_keys:
                        return {
                            kf: _safe_scalar(row_dict.get(kf)) or 0
                            for kf in ltl_keys
                        }
                    if "artificialkey" in row_dict and row_dict["artificialkey"] is not None:
                        return {"artificialkey": int(row_dict["artificialkey"])}
                    return {
                        "leagueid": int(row_dict["leagueid"]),
                        "teamid": int(row_dict["teamid"]),
                    }

                queued_ltl_deletes: set[tuple[tuple[str, Any], ...]] = set()

                def _queue_ltl_delete(row_dict: dict[str, Any], detail: str) -> None:
                    nonlocal league_team_changes
                    kdict = _ltl_key_for(row_dict)
                    sig = tuple(sorted(kdict.items()))
                    if sig in queued_ltl_deletes:
                        return
                    queued_ltl_deletes.add(sig)
                    edits.append({"op": "delete_row", "table": "leagueteamlinks", "key": kdict})
                    league_team_changes += 1
                    preview_items.append(
                        {
                            "tipo": "vinculo_liga",
                            "entidade": f"Liga {row_dict.get('leagueid')} ✕ Clube {row_dict.get('teamid')}",
                            "detalhe": detail,
                        }
                    )

                by_team_ltl: dict[int, list[dict[str, Any]]] = {}
                deleted_club_set = set(deleted_club_ids)
                deleted_league_set = set(deleted_league_ids)
                for sr in src_ltl_rows:
                    if sr.get("teamid") is None or sr.get("leagueid") is None:
                        continue
                    stid = int(sr["teamid"])
                    slid = int(sr["leagueid"])
                    if stid in deleted_club_set or slid in deleted_league_set:
                        _queue_ltl_delete(sr, "Vínculo liga–clube removido")
                        continue
                    by_team_ltl.setdefault(stid, []).append(sr)

                team_league_by_id = {
                    int(t["teamid"]): (
                        int(t["leagueid"]) if str(t["leagueid"] or "").isdigit() and int(t["leagueid"]) > 0 else None
                    )
                    for t in team_rows
                }
                for tid in sorted(touched_team_ids):
                    desired_lid = team_league_by_id.get(tid)
                    current_rows = by_team_ltl.get(tid, [])
                    current_lids = [int(r["leagueid"]) for r in current_rows]
                    if desired_lid is None:
                        for old_row in current_rows:
                            _queue_ltl_delete(old_row, "Clube desvinculado da liga")
                        continue
                    if desired_lid in current_lids:
                        continue
                    # Move vínculo antigo (quando único) ou insere novo vínculo para o clube
                    if len(current_rows) == 1 and ltl_keys == ["artificialkey"]:
                        old_row = current_rows[0]
                        edits.append(
                            {
                                "op": "update_row",
                                "table": "leagueteamlinks",
                                "key": _ltl_key_for(old_row),
                                "values": {"leagueid": desired_lid},
                            }
                        )
                        league_team_changes += 1
                        preview_items.append(
                            {
                                "tipo": "vinculo_liga",
                                "entidade": f"Clube {tid} → Liga {desired_lid}",
                                "detalhe": f"Movido da liga {old_row.get('leagueid')} para {desired_lid}",
                            }
                        )
                    else:
                        preserved_base: dict[str, Any] = {}
                        if len(current_rows) == 1:
                            old_row = current_rows[0]
                            preserved_base = _clean_record(old_row)
                            _queue_ltl_delete(old_row, f"Clube movido da liga {old_row.get('leagueid')}")
                        new_ltl: dict[str, int | str] = {
                            **template_ltl,
                            **preserved_base,
                            "leagueid": desired_lid,
                            "teamid": tid,
                        }
                        if (ltl_meta and "artificialkey" in ltl_meta["fields"]) or (
                            "artificialkey" in new_ltl
                        ):
                            max_akey += 1
                            new_ltl["artificialkey"] = max_akey
                        new_ltl = _fill_missing_meta_defaults(new_ltl, ltl_meta, template_ltl)
                        filtered_ltl = _filter_to_meta_fields(new_ltl, ltl_meta)
                        edits.append(
                            {"op": "insert_row", "table": "leagueteamlinks", "values": filtered_ltl}
                        )
                        league_team_changes += 1
                        preview_items.append(
                            {
                                "tipo": "vinculo_liga",
                                "entidade": f"Liga {desired_lid} ← Clube {tid}",
                                "detalhe": "Clube vinculado à liga",
                            }
                        )

    # 5. Vínculos de elenco / transferências (teamplayerlinks)
    link_rows = conn.execute("SELECT * FROM teamplayerlinks ORDER BY artificialkey ASC").fetchall()
    links_added = 0
    links_updated = 0
    current_link_pairs: set[tuple[int, int]] = set()
    for lr in link_rows:
        tid = int(lr["teamid"])
        pid = int(lr["playerid"])
        current_link_pairs.add((tid, pid))
        raw_obj = _parse_json_obj(lr["raw_json"])
        status = raw_obj.get("link_status")
        if status == "added":
            edits.append(
                {
                    "op": "insert_row",
                    "table": "teamplayerlinks",
                    "values": {
                        "teamid": tid,
                        "playerid": pid,
                        "jerseynumber": int(lr["jerseynumber"]),
                        "position": int(lr["position"]),
                        "iscaptain": int(lr["is_captain"]),
                    },
                }
            )
            links_added += 1
            preview_items.append(
                {
                    "tipo": "vinculo_criado",
                    "entidade": f"Clube {tid} ← Jogador {pid}",
                    "detalhe": f"Adicionado/transferido (camisa {lr['jerseynumber']})",
                }
            )
        elif status == "updated":
            edits.append(
                {
                    "op": "update_row",
                    "table": "teamplayerlinks",
                    "key": {"teamid": tid, "playerid": pid},
                    "values": {
                        "jerseynumber": int(lr["jerseynumber"]),
                        "position": int(lr["position"]),
                        "iscaptain": int(lr["is_captain"]),
                    },
                }
            )
            links_updated += 1
            preview_items.append(
                {
                    "tipo": "vinculo_editado",
                    "entidade": f"Clube {tid} · Jogador {pid}",
                    "detalhe": f"Camisa nº {lr['jerseynumber']}" + (" (Capitão)" if lr["is_captain"] else ""),
                }
            )

    if last_patch_at:
        removed_link_rows = conn.execute(
            """
            SELECT details_json FROM audit_log
            WHERE action = 'remocao_vinculo' AND created_at > ?
            """,
            (last_patch_at,),
        ).fetchall()
    else:
        removed_link_rows = conn.execute(
            "SELECT details_json FROM audit_log WHERE action = 'remocao_vinculo'"
        ).fetchall()
    removed_pairs: set[tuple[int, int]] = set()
    for rr in removed_link_rows:
        try:
            d = json.loads(rr["details_json"] or "{}")
            pair = (int(d["teamid"]), int(d["playerid"]))
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            continue
        if pair not in current_link_pairs and pair not in removed_pairs:
            removed_pairs.add(pair)
            edits.append(
                {
                    "op": "delete_row",
                    "table": "teamplayerlinks",
                    "key": {"teamid": pair[0], "playerid": pair[1]},
                }
            )
            preview_items.append(
                {
                    "tipo": "vinculo_excluido",
                    "entidade": f"Clube {pair[0]} ✕ Jogador {pair[1]}",
                    "detalhe": "Vínculo removido / jogador liberado",
                }
            )

    # 6. Imagens personalizadas pendentes de exportação (.dds / .rx3)
    gfx_ops: list[dict[str, Any]] = []
    if project_id is not None or assets_root is not None:
        pid_use = project_id or "default"
        gfx_ops = collect_pending_gfx_ops(conn, pid_use, assets_root=assets_root)

    if gfx_ops:
        logos_pendentes = sum(1 for op in gfx_ops if op["kind"] in ("club_logo", "league_logo"))
        kits_pendentes = sum(1 for op in gfx_ops if op["kind"] == "kit")
        rostos_pendentes = sum(1 for op in gfx_ops if op["kind"] == "player_face")
        for op in gfx_ops:
            preview_items.append(
                {
                    "tipo": op["preview_type"],
                    "entidade": op["entity_label"],
                    "detalhe": op["detail"],
                }
            )
    elif project_id is None and assets_root is None:
        # Fallback para chamadas diretas de prévia sem contexto de pasta de assets
        club_logos_pendentes = conn.execute(
            "SELECT COUNT(*) AS total FROM team_assets WHERE logo_path IS NOT NULL"
        ).fetchone()["total"]
        league_logos_pendentes = 0
        for lr in league_rows:
            lraw = _parse_json_obj(lr["raw_json"])
            if lraw.get("logo_256_file"):
                league_logos_pendentes += 1
            if lraw.get("logo_banner_file"):
                league_logos_pendentes += 1
        logos_pendentes = int(club_logos_pendentes) + league_logos_pendentes
        kits_pendentes = int(
            conn.execute(
                "SELECT COUNT(*) AS total FROM team_kits WHERE image_path IS NOT NULL"
            ).fetchone()["total"]
        )
        rostos_pendentes = int(
            conn.execute(
                "SELECT COUNT(*) AS total FROM players WHERE raw_json LIKE '%face_file%'"
            ).fetchone()["total"]
        )
    else:
        logos_pendentes = 0
        kits_pendentes = 0
        rostos_pendentes = 0

    lang_batches = collect_pending_lang_batches(conn)
    lang_pendentes = sum(int(b["total"]) for b in lang_batches)
    lang_arquivos_ok = all(bool(b["existe"]) for b in lang_batches)
    for lb in lang_batches:
        for item in lb["itens"][:30]:
            preview_items.append(
                {
                    "tipo": "texto_idioma",
                    "entidade": item["stringid"] or f"hash {item['hashid']}",
                    "detalhe": f"{lb['nome']}: \"{item['original_text']}\" → \"{item['new_text']}\"",
                }
            )

    graficos_pendentes = len(gfx_ops)
    game_dir = _resolve_game_dir(conn, meta)
    can_apply = bool(
        validation.get("ok")
        and (edits or gfx_ops or lang_batches)
        and (not edits or (source_exists and meta_exists))
        and (not gfx_ops or game_dir is not None)
        and (not lang_batches or lang_arquivos_ok)
    )

    resumo = {
        "jogadores_editados": len(edited_players) + custom_updated_count,
        "jogadores_criados": custom_inserted_count,
        "jogadores_excluidos": len(deleted_player_ids),
        "nomes_novos": new_names_count,
        "clubes_editados": clubs_edited,
        "clubes_criados": clubs_created,
        "clubes_excluidos": len(deleted_club_ids),
        "ligas_editadas": leagues_edited,
        "ligas_criadas": leagues_created,
        "ligas_excluidas": len(deleted_league_ids),
        "ligas_modificadas": leagues_edited + leagues_created + len(deleted_league_ids),
        "vinculos_liga_alterados": league_team_changes,
        "vinculos_alterados": links_added + links_updated + len(removed_pairs),
        "logos_pendentes": int(logos_pendentes),
        "kits_pendentes": int(kits_pendentes),
        "rostos_pendentes": int(rostos_pendentes),
        "graficos_pendentes": int(graficos_pendentes),
        "idioma_pendentes": int(lang_pendentes),
        "estadios_modificados": int(estadios_mod),
        "treinadores_modificados": int(treinadores_mod),
        "formacoes_modificadas": int(formacoes_mod),
        "total_operacoes": len(edits) + len(gfx_ops) + int(lang_pendentes),
    }

    return {
        "source_db_path": str(source_db),
        "source_meta_xml": str(source_meta),
        "source_exists": source_exists,
        "meta_exists": meta_exists,
        "game_dir_exists": game_dir is not None,
        "sha256_alterado": sha256_changed,
        "last_patch_at": last_patch_at,
        "last_backup_path": meta.get("last_backup_path"),
        "docs_fifa_dir": str(docs_dir) if docs_dir else None,
        "arquivos_squad": squad_files,
        "arquivos_bh": bh_files,
        "validacao": validation,
        "resumo": resumo,
        "itens": preview_items[:150],
        "pode_aplicar": can_apply,
        "edits": edits,
        "gfx_ops": gfx_ops,
        "lang_batches": lang_batches,
        "game_dir": str(game_dir) if game_dir else None,
    }


def _mark_exported_clean(conn: sqlite3.Connection, new_sha256: str | None, backup_dir: str | None) -> None:
    """Limpa flags `is_modified` após gravação bem-sucedida para o próximo patch ser incremental."""
    custom_players = conn.execute(
        "SELECT playerid, raw_json FROM players WHERE is_custom = 1 AND is_modified = 1"
    ).fetchall()
    for cp in custom_players:
        praw = _parse_json_obj(cp["raw_json"])
        if not praw.get("patched_to_db"):
            praw["patched_to_db"] = True
            conn.execute(
                "UPDATE players SET raw_json = ? WHERE playerid = ?",
                (json.dumps(praw, ensure_ascii=False), int(cp["playerid"])),
            )
    conn.execute("UPDATE players SET is_modified = 0 WHERE is_modified = 1")

    team_rows = conn.execute("SELECT teamid, raw_json FROM teams").fetchall()
    for t in team_rows:
        raw_obj = _parse_json_obj(t["raw_json"])
        changed = False
        if raw_obj.get("is_custom") and not raw_obj.get("patched_to_db"):
            raw_obj["patched_to_db"] = True
            changed = True
        if raw_obj.get("is_modified"):
            raw_obj["is_modified"] = False
            changed = True
        if changed:
            conn.execute(
                "UPDATE teams SET raw_json = ? WHERE teamid = ?",
                (json.dumps(raw_obj, ensure_ascii=False), int(t["teamid"])),
            )

    league_rows = conn.execute(
        "SELECT leagueid, is_custom, raw_json FROM leagues WHERE is_modified = 1 OR is_custom = 1"
    ).fetchall()
    for lg in league_rows:
        lraw = _parse_json_obj(lg["raw_json"])
        if lg["is_custom"] and not lraw.get("patched_to_db"):
            lraw["patched_to_db"] = True
            conn.execute(
                "UPDATE leagues SET raw_json = ?, is_modified = 0 WHERE leagueid = ?",
                (json.dumps(lraw, ensure_ascii=False), int(lg["leagueid"])),
            )
        else:
            conn.execute(
                "UPDATE leagues SET is_modified = 0 WHERE leagueid = ?",
                (int(lg["leagueid"]),),
            )

    ensure_world_tables(conn)
    for table, pk in (("stadiums", "stadiumid"), ("managers", "managerid"), ("formations", "formationid")):
        wrows = conn.execute(
            f"SELECT {pk}, is_custom, raw_json FROM {table} WHERE is_modified = 1 OR is_custom = 1"
        ).fetchall()
        for wr in wrows:
            wraw = _parse_json_obj(wr["raw_json"])
            if wr["is_custom"] and not wraw.get("patched_to_db"):
                wraw["patched_to_db"] = True
                conn.execute(
                    f"UPDATE {table} SET raw_json = ?, is_modified = 0 WHERE {pk} = ?",
                    (json.dumps(wraw, ensure_ascii=False), int(wr[pk])),
                )
            else:
                conn.execute(
                    f"UPDATE {table} SET is_modified = 0 WHERE {pk} = ?",
                    (int(wr[pk]),),
                )

    link_rows = conn.execute("SELECT artificialkey, raw_json FROM teamplayerlinks").fetchall()
    for lr in link_rows:
        raw_obj = _parse_json_obj(lr["raw_json"])
        if "link_status" in raw_obj:
            raw_obj.pop("link_status", None)
            conn.execute(
                "UPDATE teamplayerlinks SET raw_json = ? WHERE artificialkey = ?",
                (json.dumps(raw_obj, ensure_ascii=False), int(lr["artificialkey"])),
            )
    if new_sha256 is not None:
        conn.execute(
            """
            UPDATE project_meta
            SET source_db_sha256 = ?,
                last_backup_path = COALESCE(?, last_backup_path),
                last_patch_at = datetime('now'),
                updated_at = datetime('now')
            WHERE id = 1
            """,
            (new_sha256, backup_dir),
        )


def _clear_project_gfx_cache(project_id: str, assets_root: Path | None = None) -> None:
    if not assets_root and not SAFE_PROJECT_ID.match(project_id):
        return
    base = assets_root or (PROJECTS_DIR / f"{project_id}_assets")
    cache_dir = base / "_game_cache"
    if cache_dir.is_dir():
        shutil.rmtree(cache_dir, ignore_errors=True)
    invalidate_game_index_cache()


def export_patch_copy(
    conn: sqlite3.Connection,
    project_id: str,
    exports_root: Path,
    assets_root: Path | None = None,
) -> dict[str, Any]:
    """Gera uma cópia patcheada de `fifa_ng_db.db` e gráficos (.dds/.rx3) sem alterar o jogo."""
    plan = build_patch_plan(conn, project_id=project_id, assets_root=assets_root)
    if not plan["validacao"]["ok"]:
        raise PatcherError(
            "O projeto possui erros críticos de validação. Corrija-os antes de exportar (F5)."
        )
    if plan["edits"] and (not plan["source_exists"] or not plan["meta_exists"]):
        raise PatcherError("Arquivos originais fifa_ng_db.db / meta.xml não encontrados neste PC.")
    if not plan["edits"] and not plan["gfx_ops"] and not plan.get("lang_batches"):
        raise PatcherError("Nenhuma alteração pendente em jogadores, ligas, clubes, idioma ou gráficos para exportar.")

    try:
        rendered_gfx = render_gfx_files(conn, plan["gfx_ops"])
    except GfxExportError as exc:
        raise PatcherError(f"Erro ao converter imagens personalizadas: {exc}") from exc

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = (exports_root / f"{project_id}_{ts}").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    out_db = out_dir / Path(plan["source_db_path"]).name

    if plan["edits"]:
        try:
            bytes_written = apply_batch(
                plan["source_db_path"],
                plan["source_meta_xml"],
                plan["edits"],
                out_db,
            )
            check = read_table(out_db, plan["source_meta_xml"], "players")
            verified_players = len(check.get("rows", []))
        except T3DBError as exc:
            raise PatcherError(f"Falha ao gerar arquivo t3db: {exc}", status_code=500) from exc
    elif plan["source_exists"]:
        shutil.copy2(plan["source_db_path"], out_db)
        bytes_written = out_db.stat().st_size
        verified_players = int(conn.execute("SELECT COUNT(*) FROM players").fetchone()[0])
    else:
        bytes_written = 0
        verified_players = int(conn.execute("SELECT COUNT(*) FROM players").fetchone()[0])

    for vpath, blob in rendered_gfx:
        target = (out_dir / vpath.strip().lstrip("/\\")).resolve()
        if not target.is_relative_to(out_dir):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blob)

    lang_exported = 0
    for lb in plan.get("lang_batches", []):
        if not lb.get("existe"):
            continue
        out_loc = out_dir / "data" / "loc" / lb["nome"]
        out_loc.parent.mkdir(parents=True, exist_ok=True)
        try:
            serialize_lang_batch(lb, out_loc)
            lang_exported += int(lb["total"])
        except LangServiceError as exc:
            raise PatcherError(f"Falha ao exportar idioma {lb['nome']}: {exc.mensagem}", status_code=500) from exc

    total_ops = len(plan["edits"]) + len(plan["gfx_ops"]) + lang_exported
    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, message, details_json)
        VALUES ('exportacao_patch', 'project', ?, ?)
        """,
        (
            f"Cópia patcheada exportada ({total_ops} operação(ões), {len(rendered_gfx)} gráfico(s), {lang_exported} texto(s) de idioma).",
            json.dumps(
                {
                    "arquivo": str(out_db if out_db.is_file() else out_dir),
                    "operacoes": total_ops,
                    "graficos": len(rendered_gfx),
                    "idiomas": lang_exported,
                    "jogadores_lidos": verified_players,
                },
                ensure_ascii=False,
            ),
        ),
    )
    conn.commit()

    return {
        "exportado": True,
        "arquivo": str(out_db if out_db.is_file() else out_dir),
        "bytes": bytes_written,
        "operacoes": total_ops,
        "graficos_exportados": len(rendered_gfx),
        "idiomas_exportados": lang_exported,
        "jogadores_verificados": verified_players,
        "sha256": sha256_file(out_db) if out_db.is_file() else "",
    }


def apply_patch_to_game(
    conn: sqlite3.Connection,
    project_id: str,
    backup_root: Path,
    clean_squads: bool = True,
    label: str = "Backup automático pré-patch",
    assets_root: Path | None = None,
) -> dict[str, Any]:
    """Aplica banco e imagens personalizadas (.dds/.rx3/.bh) no FIFA 14 com backup e rollback."""
    plan = build_patch_plan(conn, project_id=project_id, assets_root=assets_root)
    if not plan["validacao"]["ok"]:
        raise PatcherError(
            "O projeto possui erros críticos de validação. Corrija-os antes de aplicar o patch (F5)."
        )
    if plan["edits"] and (not plan["source_exists"] or not plan["meta_exists"]):
        raise PatcherError("Arquivos originais fifa_ng_db.db / meta.xml não encontrados neste PC.")
    if not plan["edits"] and not plan["gfx_ops"] and not plan.get("lang_batches"):
        raise PatcherError("Nenhuma alteração pendente em jogadores, ligas, clubes, idioma ou gráficos para aplicar.")

    source_db = Path(plan["source_db_path"])
    source_meta = Path(plan["source_meta_xml"])

    game_dir: Path | None = Path(plan["game_dir"]) if plan.get("game_dir") else None
    if plan["gfx_ops"] and (game_dir is None or not game_dir.is_dir()):
        raise PatcherError(
            "Pasta 'Game' do FIFA 14 não encontrada para gravar escudos, kits, logos e rostos."
        )

    rendered_gfx: list[tuple[str, bytes]] = []
    bh_patches: list[tuple[Path, bytes]] = []
    if plan["gfx_ops"] and game_dir is not None:
        try:
            rendered_gfx = render_gfx_files(conn, plan["gfx_ops"])
        except GfxExportError as exc:
            raise PatcherError(f"Erro ao converter imagens para DDS/RX3: {exc}") from exc

        written_vpaths = [vp for vp, _ in rendered_gfx]
        for bh_path in _scan_bh_files(game_dir):
            try:
                orig_bh = bh_path.read_bytes()
            except OSError:
                continue
            new_bh, removed = strip_conflicting_bh_entries(orig_bh, written_vpaths)
            if removed > 0:
                bh_patches.append((bh_path, new_bh))

    if not source_db.is_file():
        raise PatcherError("Arquivo original fifa_ng_db.db não encontrado neste PC para backup.")

    try:
        backup = create_backup(
            source_db=source_db,
            backup_root=backup_root,
            project_id=project_id,
            label=label,
            meta_xml=source_meta if source_meta.is_file() else None,
        )
    except SafetyError as exc:
        raise PatcherError(str(exc), status_code=500) from exc

    bytes_written = 0
    if plan["edits"]:
        with tempfile.TemporaryDirectory() as tmp_dir:
            staged_db = Path(tmp_dir) / source_db.name
            try:
                bytes_written = apply_batch(source_db, source_meta, plan["edits"], staged_db)
                check = read_table(staged_db, source_meta, "players")
                verified_players = len(check.get("rows", []))
            except T3DBError as exc:
                raise PatcherError(
                    f"Falha ao serializar patch via t3db. O jogo original NÃO foi alterado. ({exc})",
                    status_code=500,
                ) from exc

            try:
                atomic_replace_file(staged_db, source_db)
            except SafetyError as exc:
                raise PatcherError(str(exc), status_code=500) from exc
    else:
        bytes_written = source_db.stat().st_size
        verified_players = int(conn.execute("SELECT COUNT(*) FROM players").fetchone()[0])

    gfx_stats = {"files_written": 0, "bh_updated": 0}
    if rendered_gfx and game_dir is not None:
        try:
            gfx_stats = apply_gfx_with_backup(
                game_dir=game_dir,
                rendered_files=rendered_gfx,
                bh_patches=bh_patches,
                backup_dir=Path(backup["backup_dir"]),
            )
        except SafetyError as exc:
            raise PatcherError(str(exc), status_code=500) from exc

    lang_stats = {"lang_updated": 0}
    lang_applied_count = 0
    lang_batches = plan.get("lang_batches", [])
    if lang_batches:
        with tempfile.TemporaryDirectory() as tmp_lang_dir:
            staged_pairs: list[tuple[Path, Path]] = []
            applied_paths: list[str] = []
            for lb in lang_batches:
                if not lb.get("existe"):
                    raise PatcherError(f"Arquivo de idioma não encontrado: {lb['lang_db_path']}")
                staged_loc = Path(tmp_lang_dir) / lb["nome"]
                try:
                    serialize_lang_batch(lb, staged_loc)
                except LangServiceError as exc:
                    raise PatcherError(
                        f"Falha ao serializar idioma {lb['nome']}. O jogo original NÃO foi alterado. ({exc.mensagem})",
                        status_code=500,
                    ) from exc
                staged_pairs.append((staged_loc, Path(lb["lang_db_path"])))
                applied_paths.append(lb["lang_db_path"])
                lang_applied_count += int(lb["total"])
            try:
                lang_stats = apply_lang_with_backup(staged_pairs, Path(backup["backup_dir"]))
            except SafetyError as exc:
                raise PatcherError(str(exc), status_code=500) from exc
            clear_applied_lang_overrides(conn, applied_paths)

    removed_squads: list[str] = []
    if clean_squads:
        docs_dir = detect_documents_fifa_dir()
        removed_squads = archive_and_clear_squad_files(docs_dir, Path(backup["backup_dir"]))

    new_hash = sha256_file(source_db)
    _mark_exported_clean(conn, new_hash, backup["backup_dir"])
    mark_gfx_exported(conn, plan["gfx_ops"])
    _clear_project_gfx_cache(project_id, assets_root=assets_root)

    total_ops = len(plan["edits"]) + len(plan["gfx_ops"]) + lang_applied_count
    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, message, details_json)
        VALUES ('aplicacao_patch', 'project', ?, ?)
        """,
        (
            f"Patch aplicado no jogo ({total_ops} operação(ões), {gfx_stats['files_written']} gráfico(s), {lang_applied_count} texto(s) de idioma, backup {backup['backup_id']}).",
            json.dumps(
                {
                    "backup_id": backup["backup_id"],
                    "operacoes": total_ops,
                    "bytes": bytes_written,
                    "jogadores_verificados": verified_players,
                    "graficos_aplicados": gfx_stats["files_written"],
                    "bh_atualizados": gfx_stats["bh_updated"],
                    "idiomas_aplicados": lang_applied_count,
                    "arquivos_idioma": lang_stats["lang_updated"],
                    "squads_removidos": removed_squads,
                    "novo_sha256": new_hash,
                },
                ensure_ascii=False,
            ),
        ),
    )
    conn.commit()

    return {
        "aplicado": True,
        "backup_id": backup["backup_id"],
        "backup_dir": backup["backup_dir"],
        "operacoes": total_ops,
        "bytes": bytes_written,
        "jogadores_verificados": verified_players,
        "graficos_aplicados": gfx_stats["files_written"],
        "bh_atualizados": gfx_stats["bh_updated"],
        "idiomas_aplicados": lang_applied_count,
        "squads_removidos": removed_squads,
        "arquivos_bh": plan["arquivos_bh"],
        "novo_sha256": new_hash,
    }
