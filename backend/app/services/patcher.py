"""Gerador de diff e aplicador de patch seguro (SQLite isolado -> fifa_ng_db.db).

Regras de segurança:
  - Nunca reimplementa Huffman/CRC: toda serialização passa por `t3db_bridge.apply_batch`.
  - Bloqueia aplicação se `validate_project` apontar erros críticos.
  - Cria backup verificado por SHA-256 antes de substituir `fifa_ng_db.db`.
  - Executa read-back de verificação no arquivo temporário antes da troca atômica.
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.app.core.safety import (
    SafetyError,
    archive_and_clear_squad_files,
    atomic_replace_file,
    create_backup,
    detect_documents_fifa_dir,
    find_bh_files,
    list_squad_files,
    sha256_file,
)
from backend.app.services.clubs_service import ensure_club_tables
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


def build_patch_plan(conn: sqlite3.Connection) -> dict[str, Any]:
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
    for p in custom_players:
        pd = dict(p)
        try:
            raw_extra = json.loads(pd.get("raw_json") or "{}")
        except json.JSONDecodeError:
            raw_extra = {}
        merged = {**raw_extra, **{col: pd[col] for col in PLAYER_EXPORT_COLUMNS if col in pd}}
        values = _clean_record(merged, exclude=INTERNAL_PLAYER_FIELDS)
        for ncol in ("firstnameid", "lastnameid", "commonnameid", "playerjerseynameid"):
            nid = int(pd.get(ncol) or 0)
            if nid > 0:
                referenced_name_ids.add(nid)
        edits.append({"op": "insert_row", "table": "players", "values": values})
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

    # 4. Clubes criados/editados (lendo flags em raw_json sem alterar schema.sql)
    team_rows = conn.execute("SELECT * FROM teams ORDER BY teamid ASC").fetchall()
    clubs_created = 0
    clubs_edited = 0
    for t in team_rows:
        td = dict(t)
        try:
            raw_obj = json.loads(td.get("raw_json") or "{}")
        except json.JSONDecodeError:
            raw_obj = {}
        is_c = bool(raw_obj.get("is_custom"))
        is_m = bool(raw_obj.get("is_modified"))
        if not is_m:
            continue
        base_vals = _clean_record(
            {col: td[col] for col in TEAM_EXPORT_COLUMNS if col in td}
        )
        if is_c:
            edits.append({"op": "insert_row", "table": "teams", "values": base_vals})
            clubs_created += 1
            preview_items.append(
                {
                    "tipo": "clube_criado",
                    "entidade": f"{td['teamname']} (ID {td['teamid']})",
                    "detalhe": "Novo clube adicionado",
                }
            )
        else:
            upd_vals = {k: v for k, v in base_vals.items() if k != "teamid"}
            edits.append(
                {
                    "op": "update_row",
                    "table": "teams",
                    "key": {"teamid": int(td["teamid"])},
                    "values": upd_vals,
                }
            )
            clubs_edited += 1
            preview_items.append(
                {
                    "tipo": "clube_editado",
                    "entidade": f"{td['teamname']} (ID {td['teamid']})",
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

    # 5. Vínculos de elenco / transferências (teamplayerlinks)
    link_rows = conn.execute("SELECT * FROM teamplayerlinks ORDER BY artificialkey ASC").fetchall()
    links_added = 0
    links_updated = 0
    current_link_pairs: set[tuple[int, int]] = set()
    for lr in link_rows:
        tid = int(lr["teamid"])
        pid = int(lr["playerid"])
        current_link_pairs.add((tid, pid))
        try:
            raw_obj = json.loads(lr["raw_json"] or "{}")
        except json.JSONDecodeError:
            raw_obj = {}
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

    # 6. Avisos informativos sobre ligas, logos e kits PNG (ativos fora do .db principal)
    ligas_modificadas = conn.execute(
        "SELECT COUNT(*) AS total FROM leagues WHERE is_modified = 1 OR is_custom = 1"
    ).fetchone()["total"]
    logos_pendentes = conn.execute(
        "SELECT COUNT(*) AS total FROM team_assets WHERE logo_path IS NOT NULL"
    ).fetchone()["total"]
    kits_pendentes = conn.execute(
        "SELECT COUNT(*) AS total FROM team_kits WHERE image_path IS NOT NULL"
    ).fetchone()["total"]

    resumo = {
        "jogadores_editados": len(edited_players),
        "jogadores_criados": len(custom_players),
        "jogadores_excluidos": len(deleted_player_ids),
        "nomes_novos": new_names_count,
        "clubes_editados": clubs_edited,
        "clubes_criados": clubs_created,
        "clubes_excluidos": len(deleted_club_ids),
        "vinculos_alterados": links_added + links_updated + len(removed_pairs),
        "ligas_modificadas": int(ligas_modificadas),
        "logos_pendentes": int(logos_pendentes),
        "kits_pendentes": int(kits_pendentes),
        "total_operacoes": len(edits),
    }

    return {
        "source_db_path": str(source_db),
        "source_meta_xml": str(source_meta),
        "source_exists": source_exists,
        "meta_exists": meta_exists,
        "sha256_alterado": sha256_changed,
        "last_patch_at": last_patch_at,
        "last_backup_path": meta.get("last_backup_path"),
        "docs_fifa_dir": str(docs_dir) if docs_dir else None,
        "arquivos_squad": squad_files,
        "arquivos_bh": bh_files,
        "validacao": validation,
        "resumo": resumo,
        "itens": preview_items[:120],
        "pode_aplicar": bool(
            validation.get("ok") and source_exists and meta_exists and len(edits) > 0
        ),
        "edits": edits,
    }


def _mark_exported_clean(conn: sqlite3.Connection, new_sha256: str | None, backup_dir: str | None) -> None:
    """Limpa flags `is_modified` após gravação bem-sucedida para o próximo patch ser incremental."""
    conn.execute("UPDATE players SET is_modified = 0 WHERE is_modified = 1")
    team_rows = conn.execute("SELECT teamid, raw_json FROM teams").fetchall()
    for t in team_rows:
        try:
            raw_obj = json.loads(t["raw_json"] or "{}")
        except json.JSONDecodeError:
            continue
        if raw_obj.get("is_modified"):
            raw_obj["is_modified"] = False
            conn.execute(
                "UPDATE teams SET raw_json = ? WHERE teamid = ?",
                (json.dumps(raw_obj, ensure_ascii=False), int(t["teamid"])),
            )
    link_rows = conn.execute("SELECT artificialkey, raw_json FROM teamplayerlinks").fetchall()
    for lr in link_rows:
        try:
            raw_obj = json.loads(lr["raw_json"] or "{}")
        except json.JSONDecodeError:
            continue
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


def export_patch_copy(
    conn: sqlite3.Connection,
    project_id: str,
    exports_root: Path,
) -> dict[str, Any]:
    """Gera uma cópia patcheada de `fifa_ng_db.db` em pasta separada sem alterar o jogo."""
    plan = build_patch_plan(conn)
    if not plan["validacao"]["ok"]:
        raise PatcherError(
            "O projeto possui erros críticos de validação. Corrija-os antes de exportar (F5)."
        )
    if not plan["source_exists"] or not plan["meta_exists"]:
        raise PatcherError("Arquivos originais fifa_ng_db.db / meta.xml não encontrados neste PC.")
    if not plan["edits"]:
        raise PatcherError("Nenhuma alteração pendente em jogadores ou clubes para exportar.")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = (exports_root / f"{project_id}_{ts}").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    out_db = out_dir / Path(plan["source_db_path"]).name

    try:
        bytes_written = apply_batch(
            plan["source_db_path"],
            plan["source_meta_xml"],
            plan["edits"],
            out_db,
        )
        # Verificação rápida de leitura de volta
        check = read_table(out_db, plan["source_meta_xml"], "players")
        verified_players = len(check.get("rows", []))
    except T3DBError as exc:
        raise PatcherError(f"Falha ao gerar arquivo t3db: {exc}", status_code=500) from exc

    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, message, details_json)
        VALUES ('exportacao_patch', 'project', ?, ?)
        """,
        (
            f"Cópia patcheada exportada ({len(plan['edits'])} operação(ões), {bytes_written} bytes).",
            json.dumps(
                {"arquivo": str(out_db), "operacoes": len(plan["edits"]), "jogadores_lidos": verified_players},
                ensure_ascii=False,
            ),
        ),
    )
    conn.commit()

    return {
        "exportado": True,
        "arquivo": str(out_db),
        "bytes": bytes_written,
        "operacoes": len(plan["edits"]),
        "jogadores_verificados": verified_players,
        "sha256": sha256_file(out_db),
    }


def apply_patch_to_game(
    conn: sqlite3.Connection,
    project_id: str,
    backup_root: Path,
    clean_squads: bool = True,
    label: str = "Backup automático pré-patch",
) -> dict[str, Any]:
    """Aplica o patch diretamente no `fifa_ng_db.db` com backup, verificação e limpeza de squads."""
    plan = build_patch_plan(conn)
    if not plan["validacao"]["ok"]:
        raise PatcherError(
            "O projeto possui erros críticos de validação. Corrija-os antes de aplicar o patch (F5)."
        )
    if not plan["source_exists"] or not plan["meta_exists"]:
        raise PatcherError("Arquivos originais fifa_ng_db.db / meta.xml não encontrados neste PC.")
    if not plan["edits"]:
        raise PatcherError("Nenhuma alteração pendente em jogadores ou clubes para aplicar.")

    source_db = Path(plan["source_db_path"])
    source_meta = Path(plan["source_meta_xml"])

    try:
        backup = create_backup(
            source_db=source_db,
            backup_root=backup_root,
            project_id=project_id,
            label=label,
            meta_xml=source_meta,
        )
    except SafetyError as exc:
        raise PatcherError(str(exc), status_code=500) from exc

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

    removed_squads: list[str] = []
    if clean_squads:
        docs_dir = detect_documents_fifa_dir()
        removed_squads = archive_and_clear_squad_files(docs_dir, Path(backup["backup_dir"]))

    new_hash = sha256_file(source_db)
    _mark_exported_clean(conn, new_hash, backup["backup_dir"])
    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, message, details_json)
        VALUES ('aplicacao_patch', 'project', ?, ?)
        """,
        (
            f"Patch aplicado no jogo ({len(plan['edits'])} operação(ões), backup {backup['backup_id']}).",
            json.dumps(
                {
                    "backup_id": backup["backup_id"],
                    "operacoes": len(plan["edits"]),
                    "bytes": bytes_written,
                    "jogadores_verificados": verified_players,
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
        "operacoes": len(plan["edits"]),
        "bytes": bytes_written,
        "jogadores_verificados": verified_players,
        "squads_removidos": removed_squads,
        "arquivos_bh": plan["arquivos_bh"],
        "novo_sha256": new_hash,
    }
