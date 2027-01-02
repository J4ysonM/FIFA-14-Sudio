"""Exportação e importação segura de pacotes de mod (`.fifa14mod.zip`).

Empacota apenas alterações/criações do projeto (ou seleção escolhida):
  - `players` + `playernames` referenciados + `teamplayerlinks`
  - `leagues` + `teams` + `team_assets` + `team_kits`
  - `stadiums`, `managers`, `formations`
  - `lang_overrides` e `compdata_files` modificados
  - Imagens customizadas em `assets/{faces,logos,kits,leagues}/`

Proteções na importação:
  - Validação do manifesto, formato e versão.
  - Verificação SHA-256 de `data.json` e de cada imagem em `assets/`.
  - Proteção contra Zip Slip, symlinks, zip bomb e arquivos falsificados.
  - Mesclagem transacional com opção de pré-visualização (`dry_run=True`).
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from backend.app.services.clubs_service import ensure_club_tables
from backend.app.services.compdata_service import ensure_compdata_tables
from backend.app.services.fifa14_assets import PROJECTS_DIR, SAFE_PROJECT_ID
from backend.app.services.lang_service import ensure_lang_tables
from backend.app.services.miniface_batch_service import detect_image_ext, safe_basename
from backend.app.services.world_service import ensure_world_tables

MODPACK_FORMAT = "fifa14-studio-mod-pack"
MODPACK_VERSION = 1

MAX_PACK_BYTES = 150 * 1024 * 1024  # 150 MB
MAX_DATA_JSON_BYTES = 50 * 1024 * 1024  # 50 MB
MAX_ASSET_BYTES = 10 * 1024 * 1024  # 10 MB por imagem
MAX_PACK_ENTRIES = 6000
MAX_TOTAL_UNCOMPRESSED = 300 * 1024 * 1024  # 300 MB

ASSET_SUBDIRS = ("faces", "logos", "kits", "leagues")
SAFE_SLUG_RE = re.compile(r"[^a-zA-Z0-9_-]+")


class ModpackError(RuntimeError):
    def __init__(self, mensagem: str, status_code: int = 422) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_code = status_code


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _parse_json_obj(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    try:
        obj = json.loads(raw or "{}")
        return obj if isinstance(obj, dict) else {}
    except (TypeError, json.JSONDecodeError):
        return {}


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (name,),
        ).fetchone()
        is not None
    )


def _table_columns(conn: sqlite3.Connection, name: str) -> list[str]:
    if not _table_exists(conn, name):
        return []
    return [str(r["name"]) for r in conn.execute(f"PRAGMA table_info({name})").fetchall()]


def _rows_as_dicts(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _slugify(text: str) -> str:
    s = SAFE_SLUG_RE.sub("_", text.strip()).strip("_")
    return (s or "meu_mod")[:64]


def _is_zip_symlink(info: zipfile.ZipInfo) -> bool:
    return ((info.external_attr >> 16) & 0o170000) == 0o120000


def _collect_export_assets(
    assets_root: Path,
    *,
    players: list[dict[str, Any]],
    team_assets: list[dict[str, Any]],
    team_kits: list[dict[str, Any]],
    leagues: list[dict[str, Any]],
) -> dict[str, bytes]:
    """Coleta imagens customizadas referenciadas pelos registros exportados."""
    found: dict[str, bytes] = {}
    if not assets_root.is_dir():
        return found

    resolved_root = assets_root.resolve()

    def _add(subdir: str, raw_name: Any) -> None:
        if not raw_name or subdir not in ASSET_SUBDIRS:
            return
        fname = safe_basename(str(raw_name))
        if not fname:
            return
        p = (resolved_root / subdir / fname).resolve()
        if not p.is_relative_to(resolved_root) or p.is_symlink() or not p.is_file():
            return
        try:
            if p.stat().st_size > MAX_ASSET_BYTES:
                return
            blob = p.read_bytes()
        except OSError:
            return
        if detect_image_ext(blob) is None:
            return
        found[f"assets/{subdir}/{fname}"] = blob

    for pl in players:
        raw = _parse_json_obj(pl.get("raw_json"))
        _add("faces", raw.get("face_file"))

    for ta in team_assets:
        _add("logos", ta.get("logo_path"))

    for tk in team_kits:
        _add("kits", tk.get("image_path"))

    for lg in leagues:
        lraw = _parse_json_obj(lg.get("raw_json"))
        _add("leagues", lraw.get("logo_256_file"))
        _add("leagues", lraw.get("logo_banner_file"))

    return found


def export_modpack(
    conn: sqlite3.Connection,
    project_id: str,
    *,
    name: str = "",
    author: str = "",
    description: str = "",
    include_players: bool = True,
    include_clubs_leagues: bool = True,
    include_world: bool = True,
    include_lang: bool = True,
    include_compdata: bool = True,
    include_graphics: bool = True,
    projects_dir: Path | None = None,
) -> tuple[str, bytes, dict[str, Any]]:
    """Gera um pacote `.fifa14mod.zip` em memória com manifest e checksums SHA-256."""
    if not SAFE_PROJECT_ID.match(project_id):
        raise ModpackError("Projeto inválido.")

    meta = conn.execute("SELECT project_name FROM project_meta WHERE id = 1").fetchone()
    proj_name = str(meta["project_name"]) if meta else project_id
    pack_name = name.strip() or f"{proj_name} Mod"

    base_dir = (projects_dir or PROJECTS_DIR).resolve()
    assets_root = (base_dir / f"{project_id}_assets").resolve()

    players: list[dict[str, Any]] = []
    playernames: list[dict[str, Any]] = []
    teamplayerlinks: list[dict[str, Any]] = []
    if include_players and _table_exists(conn, "players"):
        players = _rows_as_dicts(
            conn,
            "SELECT * FROM players WHERE is_modified = 1 OR is_custom = 1 ORDER BY playerid ASC",
        )
        name_ids: set[int] = set()
        pids: set[int] = set()
        for p in players:
            pids.add(int(p["playerid"]))
            for col in ("firstnameid", "lastnameid", "commonnameid", "playerjerseynameid"):
                nid = int(p.get(col) or 0)
                if nid > 0:
                    name_ids.add(nid)
        if name_ids and _table_exists(conn, "playernames"):
            placeholders = ",".join("?" for _ in name_ids)
            playernames = _rows_as_dicts(
                conn,
                f"SELECT * FROM playernames WHERE nameid IN ({placeholders}) ORDER BY nameid ASC",
                tuple(sorted(name_ids)),
            )
        if _table_exists(conn, "teamplayerlinks"):
            if pids:
                placeholders = ",".join("?" for _ in pids)
                teamplayerlinks = _rows_as_dicts(
                    conn,
                    f"SELECT * FROM teamplayerlinks WHERE playerid IN ({placeholders}) OR raw_json LIKE '%link_status%'",
                    tuple(sorted(pids)),
                )
            else:
                teamplayerlinks = _rows_as_dicts(
                    conn,
                    "SELECT * FROM teamplayerlinks WHERE raw_json LIKE '%link_status%'",
                )

    leagues: list[dict[str, Any]] = []
    teams: list[dict[str, Any]] = []
    team_assets: list[dict[str, Any]] = []
    team_kits: list[dict[str, Any]] = []
    if include_clubs_leagues:
        if _table_exists(conn, "leagues"):
            leagues = _rows_as_dicts(
                conn,
                "SELECT * FROM leagues WHERE is_modified = 1 OR is_custom = 1 OR raw_json LIKE '%logo_%' ORDER BY leagueid ASC",
            )
        if _table_exists(conn, "teams"):
            all_teams = _rows_as_dicts(conn, "SELECT * FROM teams ORDER BY teamid ASC")
            teams = [
                t
                for t in all_teams
                if _parse_json_obj(t.get("raw_json")).get("is_modified")
                or _parse_json_obj(t.get("raw_json")).get("is_custom")
            ]
        if _table_exists(conn, "team_assets"):
            team_assets = _rows_as_dicts(
                conn,
                "SELECT * FROM team_assets WHERE logo_path IS NOT NULL ORDER BY teamid ASC",
            )
        if _table_exists(conn, "team_kits"):
            team_kits = _rows_as_dicts(
                conn,
                "SELECT * FROM team_kits WHERE is_modified = 1 OR image_path IS NOT NULL ORDER BY teamid ASC, kit_type ASC",
            )

    stadiums: list[dict[str, Any]] = []
    managers: list[dict[str, Any]] = []
    formations: list[dict[str, Any]] = []
    if include_world:
        if _table_exists(conn, "stadiums"):
            stadiums = _rows_as_dicts(
                conn,
                "SELECT * FROM stadiums WHERE is_modified = 1 OR is_custom = 1 ORDER BY stadiumid ASC",
            )
        if _table_exists(conn, "managers"):
            managers = _rows_as_dicts(
                conn,
                "SELECT * FROM managers WHERE is_modified = 1 OR is_custom = 1 ORDER BY managerid ASC",
            )
        if _table_exists(conn, "formations"):
            formations = _rows_as_dicts(
                conn,
                "SELECT * FROM formations WHERE is_modified = 1 OR is_custom = 1 ORDER BY formationid ASC",
            )

    lang_overrides: list[dict[str, Any]] = []
    if include_lang and _table_exists(conn, "lang_overrides"):
        lang_overrides = _rows_as_dicts(conn, "SELECT * FROM lang_overrides ORDER BY hashid ASC")

    compdata_files: list[dict[str, Any]] = []
    if include_compdata and _table_exists(conn, "compdata_files"):
        compdata_files = _rows_as_dicts(
            conn,
            "SELECT filename, virtual_path, content FROM compdata_files WHERE is_modified = 1 ORDER BY filename ASC",
        )

    assets: dict[str, bytes] = {}
    if include_graphics:
        assets = _collect_export_assets(
            assets_root,
            players=players,
            team_assets=team_assets,
            team_kits=team_kits,
            leagues=leagues,
        )

    payload_obj = {
        "players": players,
        "playernames": playernames,
        "teamplayerlinks": teamplayerlinks,
        "leagues": leagues,
        "teams": teams,
        "team_assets": team_assets,
        "team_kits": team_kits,
        "stadiums": stadiums,
        "managers": managers,
        "formations": formations,
        "lang_overrides": lang_overrides,
        "compdata_files": compdata_files,
    }
    data_bytes = json.dumps(payload_obj, ensure_ascii=False, indent=2).encode("utf-8")

    checksums = {"data.json": _sha256_bytes(data_bytes)}
    for rel, blob in sorted(assets.items()):
        checksums[rel] = _sha256_bytes(blob)

    contadores = {
        "jogadores": len(players),
        "nomes": len(playernames),
        "vinculos": len(teamplayerlinks),
        "ligas": len(leagues),
        "clubes": len(teams),
        "kits": len(team_kits),
        "escudos": len(team_assets),
        "estadios": len(stadiums),
        "treinadores": len(managers),
        "formacoes": len(formations),
        "textos_idioma": len(lang_overrides),
        "compdata": len(compdata_files),
        "imagens": len(assets),
    }

    manifest = {
        "format": MODPACK_FORMAT,
        "version": MODPACK_VERSION,
        "nome": pack_name,
        "autor": author.strip()[:80],
        "descricao": description.strip()[:500],
        "source_project": proj_name,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "contadores": contadores,
        "checksums": checksums,
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
        zf.writestr("data.json", data_bytes)
        for rel, blob in sorted(assets.items()):
            zf.writestr(rel, blob)

    zip_filename = f"{_slugify(pack_name)}.fifa14mod.zip"
    return zip_filename, buf.getvalue(), manifest


def _upsert_row(
    conn: sqlite3.Connection,
    table: str,
    pk_col: str,
    row_dict: dict[str, Any],
    *,
    allowed_cols: set[str],
    overwrite: bool,
    force_modified: bool = False,
) -> str:
    """Insere ou atualiza um registro usando exclusivamente queries parametrizadas."""
    if pk_col not in row_dict or row_dict[pk_col] is None:
        return "skipped"
    filtered = {k: v for k, v in row_dict.items() if k in allowed_cols}
    if force_modified and "is_modified" in allowed_cols:
        filtered["is_modified"] = 1
    pk_val = filtered[pk_col]
    exists = conn.execute(
        f"SELECT 1 FROM {table} WHERE {pk_col} = ?",
        (pk_val,),
    ).fetchone()
    if exists is not None:
        if not overwrite:
            return "skipped"
        upd_cols = [c for c in filtered if c != pk_col]
        if not upd_cols:
            return "skipped"
        set_sql = ", ".join(f"{c} = ?" for c in upd_cols)
        conn.execute(
            f"UPDATE {table} SET {set_sql} WHERE {pk_col} = ?",
            tuple(filtered[c] for c in upd_cols) + (pk_val,),
        )
        return "updated"

    cols = list(filtered.keys())
    col_sql = ", ".join(cols)
    ph_sql = ", ".join("?" for _ in cols)
    conn.execute(
        f"INSERT INTO {table} ({col_sql}) VALUES ({ph_sql})",
        tuple(filtered[c] for c in cols),
    )
    return "inserted"


def _read_modpack_zip(zip_bytes: bytes) -> tuple[dict[str, Any], dict[str, Any], dict[str, bytes]]:
    """Valida integridade, formato, limites e checksums SHA-256 de um `.fifa14mod.zip`."""
    if not zip_bytes:
        raise ModpackError("Arquivo de pacote vazio.")
    if len(zip_bytes) > MAX_PACK_BYTES:
        raise ModpackError("O pacote excede o limite de 150 MB.")

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise ModpackError("Arquivo ZIP inválido ou corrompido.") from exc

    total_bytes = 0
    assets: dict[str, bytes] = {}
    manifest_raw: bytes | None = None
    data_raw: bytes | None = None

    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_PACK_ENTRIES:
            raise ModpackError(f"O pacote possui entradas demais (limite: {MAX_PACK_ENTRIES}).")

        for info in infos:
            if info.is_dir():
                continue
            if _is_zip_symlink(info):
                raise ModpackError("Pacote rejeitado: contém link simbólico.")
            if info.flag_bits & 0x1:
                raise ModpackError("Pacote protegido por senha não é suportado.")

            norm = info.filename.replace("\\", "/")
            if norm.startswith("/") or ".." in PurePosixPath(norm).parts:
                raise ModpackError("Pacote rejeitado: caminho inválido detectado.")

            if norm == "manifest.json":
                if info.file_size > 2 * 1024 * 1024:
                    raise ModpackError("manifest.json excede o limite permitido.")
                with zf.open(info, "r") as fh:
                    manifest_raw = fh.read(2 * 1024 * 1024 + 1)
                total_bytes += len(manifest_raw)
            elif norm == "data.json":
                if info.file_size > MAX_DATA_JSON_BYTES:
                    raise ModpackError("data.json excede o limite de 50 MB.")
                with zf.open(info, "r") as fh:
                    data_raw = fh.read(MAX_DATA_JSON_BYTES + 1)
                total_bytes += len(data_raw)
            elif norm.startswith("assets/"):
                parts = PurePosixPath(norm).parts
                if len(parts) != 3 or parts[1] not in ASSET_SUBDIRS:
                    continue
                fname = safe_basename(parts[2])
                if not fname:
                    continue
                if info.file_size > MAX_ASSET_BYTES:
                    raise ModpackError(f"Imagem '{fname}' excede 10 MB.")
                with zf.open(info, "r") as fh:
                    blob = fh.read(MAX_ASSET_BYTES + 1)
                if len(blob) > MAX_ASSET_BYTES:
                    raise ModpackError(f"Imagem '{fname}' excede 10 MB.")
                if detect_image_ext(blob) is None:
                    raise ModpackError(f"Imagem '{fname}' inválida ou corrompida.")
                total_bytes += len(blob)
                assets[f"assets/{parts[1]}/{fname}"] = blob

            if total_bytes > MAX_TOTAL_UNCOMPRESSED:
                raise ModpackError("Tamanho descompactado excede o limite de segurança (300 MB).")

    if manifest_raw is None or data_raw is None:
        raise ModpackError("Pacote incompleto: manifest.json ou data.json ausente.")

    try:
        manifest = json.loads(manifest_raw.decode("utf-8"))
        data_obj = json.loads(data_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ModpackError("manifest.json ou data.json corrompido.") from exc

    if manifest.get("format") != MODPACK_FORMAT:
        raise ModpackError("Este arquivo não é um pacote válido do FIFA 14 Studio.")

    checksums = manifest.get("checksums") or {}
    if isinstance(checksums, dict):
        expected_data = checksums.get("data.json")
        if expected_data and _sha256_bytes(data_raw) != expected_data:
            raise ModpackError("Falha de integridade: data.json foi alterado ou corrompido.")
        for rel, blob in assets.items():
            expected = checksums.get(rel)
            if expected and _sha256_bytes(blob) != expected:
                raise ModpackError(f"Falha de integridade na imagem '{rel}'.")

    if not isinstance(data_obj, dict):
        raise ModpackError("Estrutura inválida em data.json.")

    return manifest, data_obj, assets


def import_modpack(
    conn: sqlite3.Connection,
    project_id: str,
    zip_bytes: bytes,
    *,
    dry_run: bool = True,
    overwrite: bool = True,
    include_players: bool = True,
    include_clubs_leagues: bool = True,
    include_world: bool = True,
    include_lang: bool = True,
    include_compdata: bool = True,
    include_graphics: bool = True,
    projects_dir: Path | None = None,
) -> dict[str, Any]:
    """Pré-visualiza ou mescla um pacote `.fifa14mod.zip` no projeto ativo."""
    if not SAFE_PROJECT_ID.match(project_id):
        raise ModpackError("Projeto inválido.")

    manifest, data_obj, assets = _read_modpack_zip(zip_bytes)

    ensure_club_tables(conn)
    ensure_world_tables(conn)
    ensure_lang_tables(conn)
    ensure_compdata_tables(conn)

    resumo = {
        "jogadores": len(data_obj.get("players") or []) if include_players else 0,
        "nomes": len(data_obj.get("playernames") or []) if include_players else 0,
        "vinculos": len(data_obj.get("teamplayerlinks") or []) if include_players else 0,
        "ligas": len(data_obj.get("leagues") or []) if include_clubs_leagues else 0,
        "clubes": len(data_obj.get("teams") or []) if include_clubs_leagues else 0,
        "kits": len(data_obj.get("team_kits") or []) if include_clubs_leagues else 0,
        "escudos": len(data_obj.get("team_assets") or []) if include_clubs_leagues else 0,
        "estadios": len(data_obj.get("stadiums") or []) if include_world else 0,
        "treinadores": len(data_obj.get("managers") or []) if include_world else 0,
        "formacoes": len(data_obj.get("formations") or []) if include_world else 0,
        "textos_idioma": len(data_obj.get("lang_overrides") or []) if include_lang else 0,
        "compdata": len(data_obj.get("compdata_files") or []) if include_compdata else 0,
        "imagens": len(assets) if include_graphics else 0,
    }

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "manifest": {
                "nome": manifest.get("nome", "Pacote de Mod"),
                "autor": manifest.get("autor", ""),
                "descricao": manifest.get("descricao", ""),
                "source_project": manifest.get("source_project", ""),
                "created_at": manifest.get("created_at", ""),
                "version": manifest.get("version", 1),
            },
            "resumo": resumo,
            "mensagem": "Pacote validado e íntegro (SHA-256 conferido). Pronto para importar.",
        }

    aplicados = {k: 0 for k in resumo}

    if include_clubs_leagues:
        lg_cols = set(_table_columns(conn, "leagues"))
        for row in data_obj.get("leagues") or []:
            if isinstance(row, dict) and _upsert_row(conn, "leagues", "leagueid", row, allowed_cols=lg_cols, overwrite=overwrite, force_modified=True) != "skipped":
                aplicados["ligas"] += 1

        tm_cols = set(_table_columns(conn, "teams"))
        for row in data_obj.get("teams") or []:
            if not isinstance(row, dict):
                continue
            r_copy = dict(row)
            r_raw = _parse_json_obj(r_copy.get("raw_json"))
            r_raw["is_modified"] = True
            r_copy["raw_json"] = json.dumps(r_raw, ensure_ascii=False)
            if _upsert_row(conn, "teams", "teamid", r_copy, allowed_cols=tm_cols, overwrite=overwrite) != "skipped":
                aplicados["clubes"] += 1

    if include_players:
        pn_cols = set(_table_columns(conn, "playernames"))
        for row in data_obj.get("playernames") or []:
            if isinstance(row, dict) and _upsert_row(conn, "playernames", "nameid", row, allowed_cols=pn_cols, overwrite=overwrite) != "skipped":
                aplicados["nomes"] += 1

        pl_cols = set(_table_columns(conn, "players"))
        for row in data_obj.get("players") or []:
            if isinstance(row, dict) and _upsert_row(conn, "players", "playerid", row, allowed_cols=pl_cols, overwrite=overwrite, force_modified=True) != "skipped":
                aplicados["jogadores"] += 1

        tpl_cols = set(_table_columns(conn, "teamplayerlinks"))
        for row in data_obj.get("teamplayerlinks") or []:
            if not isinstance(row, dict):
                continue
            pid = row.get("playerid")
            tid = row.get("teamid")
            if pid is None or tid is None:
                continue
            if not conn.execute("SELECT 1 FROM players WHERE playerid = ?", (pid,)).fetchone():
                continue
            if not conn.execute("SELECT 1 FROM teams WHERE teamid = ?", (tid,)).fetchone():
                continue
            if _upsert_row(conn, "teamplayerlinks", "artificialkey", row, allowed_cols=tpl_cols, overwrite=overwrite) != "skipped":
                aplicados["vinculos"] += 1

    if include_clubs_leagues:

        ta_cols = set(_table_columns(conn, "team_assets"))
        for row in data_obj.get("team_assets") or []:
            if isinstance(row, dict):
                tid = row.get("teamid")
                if tid is not None and conn.execute("SELECT 1 FROM teams WHERE teamid = ?", (tid,)).fetchone():
                    if _upsert_row(conn, "team_assets", "teamid", row, allowed_cols=ta_cols, overwrite=overwrite) != "skipped":
                        aplicados["escudos"] += 1

        tk_cols = set(_table_columns(conn, "team_kits"))
        for row in data_obj.get("team_kits") or []:
            if isinstance(row, dict):
                tid = row.get("teamid")
                ktype = row.get("kit_type")
                if tid is not None and ktype and conn.execute("SELECT 1 FROM teams WHERE teamid = ?", (tid,)).fetchone():
                    filtered = {k: v for k, v in row.items() if k in tk_cols}
                    filtered["is_modified"] = 1
                    exists = conn.execute(
                        "SELECT 1 FROM team_kits WHERE teamid = ? AND kit_type = ?",
                        (tid, ktype),
                    ).fetchone()
                    if exists and not overwrite:
                        continue
                    cols = list(filtered.keys())
                    if exists:
                        upd = [c for c in cols if c not in ("teamid", "kit_type")]
                        if upd:
                            conn.execute(
                                f"UPDATE team_kits SET {', '.join(f'{c} = ?' for c in upd)} WHERE teamid = ? AND kit_type = ?",
                                tuple(filtered[c] for c in upd) + (tid, ktype),
                            )
                            aplicados["kits"] += 1
                    else:
                        conn.execute(
                            f"INSERT INTO team_kits ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                            tuple(filtered[c] for c in cols),
                        )
                        aplicados["kits"] += 1

    if include_world:
        for tbl, pk, key in (
            ("stadiums", "stadiumid", "estadios"),
            ("managers", "managerid", "treinadores"),
            ("formations", "formationid", "formacoes"),
        ):
            cols = set(_table_columns(conn, tbl))
            for row in data_obj.get(tbl) or []:
                if isinstance(row, dict) and _upsert_row(conn, tbl, pk, row, allowed_cols=cols, overwrite=overwrite, force_modified=True) != "skipped":
                    aplicados[key] += 1

    if include_lang:
        for row in data_obj.get("lang_overrides") or []:
            if not isinstance(row, dict):
                continue
            ldp = str(row.get("lang_db_path") or "")
            hid = row.get("hashid")
            if not ldp or hid is None:
                continue
            if overwrite:
                conn.execute(
                    """
                    INSERT INTO lang_overrides
                        (lang_db_path, hashid, stringid, original_text, new_text, entity_type, entity_id, is_new, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
                    ON CONFLICT(lang_db_path, hashid) DO UPDATE SET
                        new_text = excluded.new_text,
                        stringid = excluded.stringid,
                        updated_at = datetime('now')
                    """,
                    (
                        ldp,
                        int(hid),
                        str(row.get("stringid") or ""),
                        str(row.get("original_text") or ""),
                        str(row.get("new_text") or ""),
                        str(row.get("entity_type") or "custom"),
                        row.get("entity_id"),
                        int(bool(row.get("is_new"))),
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO lang_overrides
                        (lang_db_path, hashid, stringid, original_text, new_text, entity_type, entity_id, is_new)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ldp,
                        int(hid),
                        str(row.get("stringid") or ""),
                        str(row.get("original_text") or ""),
                        str(row.get("new_text") or ""),
                        str(row.get("entity_type") or "custom"),
                        row.get("entity_id"),
                        int(bool(row.get("is_new"))),
                    ),
                )
            aplicados["textos_idioma"] += 1

    if include_compdata:
        for row in data_obj.get("compdata_files") or []:
            if not isinstance(row, dict):
                continue
            fname = safe_basename(str(row.get("filename") or "")).lower()
            if not fname.endswith(".txt"):
                continue
            content = str(row.get("content") or "")
            exists = conn.execute(
                "SELECT 1 FROM compdata_files WHERE filename = ?",
                (fname,),
            ).fetchone()
            if exists and not overwrite:
                continue
            if exists:
                conn.execute(
                    "UPDATE compdata_files SET content = ?, is_modified = 1, updated_at = datetime('now') WHERE filename = ?",
                    (content, fname),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO compdata_files (filename, source_origin, virtual_path, original_content, content, is_modified)
                    VALUES (?, 'modpack', ?, '', ?, 1)
                    """,
                    (fname, f"data/compdata/{fname}", content),
                )
            aplicados["compdata"] += 1

    if include_graphics and assets:
        base_dir = (projects_dir or PROJECTS_DIR).resolve()
        assets_root = (base_dir / f"{project_id}_assets").resolve()
        for rel, blob in assets.items():
            parts = PurePosixPath(rel).parts
            if len(parts) != 3 or parts[1] not in ASSET_SUBDIRS:
                continue
            subdir = parts[1]
            fname = safe_basename(parts[2])
            if not fname:
                continue
            dest_dir = (assets_root / subdir).resolve()
            dest_dir.mkdir(parents=True, exist_ok=True)
            target = (dest_dir / fname).resolve()
            if not target.is_relative_to(dest_dir):
                continue
            if target.exists() and not overwrite:
                continue
            target.write_bytes(blob)
            aplicados["imagens"] += 1

    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, message, details_json)
        VALUES ('importacao_pacote_mod', 'project', ?, ?)
        """,
        (
            f"Pacote de mod '{manifest.get('nome', 'Mod')}' importado.",
            json.dumps(aplicados, ensure_ascii=False),
        ),
    )
    conn.commit()

    return {
        "ok": True,
        "dry_run": False,
        "manifest": {
            "nome": manifest.get("nome", "Pacote de Mod"),
            "autor": manifest.get("autor", ""),
            "descricao": manifest.get("descricao", ""),
            "source_project": manifest.get("source_project", ""),
            "created_at": manifest.get("created_at", ""),
            "version": manifest.get("version", 1),
        },
        "resumo": aplicados,
        "mensagem": f"Pacote '{manifest.get('nome', 'Mod')}' importado com sucesso. Use o Patch para gravar no jogo.",
    }
