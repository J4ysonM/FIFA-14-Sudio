"""Serviço para inspeção, edição, validação e gravação segura de `compdata` do FIFA 14.

Suporta os arquivos de torneios e calendário (`compobj.txt`, `settings.txt`,
`schedule.txt`, `advancement.txt`, `initteams.txt`, `standings.txt`, `tasks.txt`,
`compids.txt`, etc.), lendo primeiro arquivos soltos em `Game/data/` e, quando
ausentes, extraindo diretamente dos arquivos `.big`/`.bh` via `fifa14_assets`.
Gravação no jogo cria backup verificado por SHA-256 e usa troca atômica.
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.app.core.safety import atomic_replace_file, sha256_file
from backend.app.services.fifa14_assets import (
    _read_location_bytes,
    find_game_dir,
    get_game_index,
    invalidate_game_index_cache,
)

_DDL_LOCK = threading.Lock()

MAX_COMPDATA_BYTES = 10 * 1024 * 1024  # 10 MB por arquivo texto
SAFE_COMPDATA_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]+\.txt$")
SAFE_PROJECT_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")
SAFE_BACKUP_ID_RE = re.compile(r"^compdata_\d{8}_\d{6}(?:_\d+)?$")

KNOWN_COMPDATA_FILES = (
    "compids.txt",
    "compobj.txt",
    "settings.txt",
    "advancement.txt",
    "initteams.txt",
    "schedule.txt",
    "standings.txt",
    "tasks.txt",
    "weather.txt",
)

COMPDATA_SEARCH_PREFIXES = (
    "data/compdata/",
    "data/fifarna/lua/assets/compdata/",
)

SETTING_LABELS: dict[str, str] = {
    "num_games": "Jogos contra cada adversário",
    "num_teams": "Número de times",
    "promote": "Times promovidos",
    "relegate": "Times rebaixados",
    "match_day": "Dia padrão da rodada",
    "match_day_secondary": "Dia secundário da rodada",
    "is_cup": "É copa eliminatória (1=sim)",
    "nation_id": "ID do país",
    "asset_id": "ID visual (asset)",
    "rule_bookings": "Regra de cartões",
    "rule_offsides": "Regra de impedimento",
    "rule_numsubs": "Número de substituições",
    "rule_extratime": "Prorrogação",
    "rule_penalties": "Pênaltis",
    "standings_sort": "Critério de desempate",
    "schedule_year_start": "Ano inicial do calendário",
    "schedule_year_end": "Ano final do calendário",
    "schedule_seasonstart_month": "Mês de início da temporada",
}


class CompdataError(RuntimeError):
    def __init__(self, mensagem: str, status_code: int = 422) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_code = status_code


def ensure_compdata_tables(conn: sqlite3.Connection) -> None:
    """Cria tabela auxiliar `compdata_files` de forma preguiçosa sem alterar `schema.sql`."""
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'compdata_files'"
    ).fetchone()
    if row is not None:
        return
    with _DDL_LOCK:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS compdata_files (
                filename         TEXT PRIMARY KEY,
                source_origin    TEXT NOT NULL DEFAULT 'manual',
                virtual_path     TEXT NOT NULL DEFAULT '',
                original_content TEXT NOT NULL DEFAULT '',
                content          TEXT NOT NULL DEFAULT '',
                is_modified      INTEGER NOT NULL DEFAULT 0 CHECK (is_modified IN (0, 1)),
                updated_at       TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        conn.commit()


def _validate_filename(filename: str) -> str:
    clean = str(filename or "").strip().lower()
    if not SAFE_COMPDATA_NAME_RE.match(clean):
        raise CompdataError(
            "Nome de arquivo compdata inválido (use apenas letras, números, '_' ou '-' terminando em .txt)."
        )
    return clean


def _decode_text(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin1", errors="replace")


def _detect_target_subdir(game_dir: Path) -> str:
    """Determina se a instalação usa `data/fifarna/lua/assets/compdata` ou `data/compdata`."""
    alt = game_dir / "data" / "fifarna" / "lua" / "assets" / "compdata"
    std = game_dir / "data" / "compdata"
    if alt.is_dir():
        return "data/fifarna/lua/assets/compdata"
    if std.is_dir():
        return "data/compdata"
    return "data/compdata"


def sync_compdata_from_game(
    conn: sqlite3.Connection,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Lê arquivos `compdata/*.txt` soltos ou de dentro dos arquivos `.big`/`.bh`."""
    ensure_compdata_tables(conn)
    game_dir = find_game_dir(conn)
    if game_dir is None or not game_dir.is_dir():
        return {
            "ok": False,
            "importados": 0,
            "arquivos": list_compdata_files(conn),
            "mensagem": "Pasta do FIFA 14 não encontrada neste computador. Você ainda pode importar/colar arquivos compdata manualmente.",
        }

    resolved_root = game_dir.resolve()
    discovered: dict[str, tuple[str, str, bytes]] = {}  # filename -> (origin, vpath, bytes)

    # 1. Arquivos soltos em disco (prioridade máxima)
    for rel_prefix in COMPDATA_SEARCH_PREFIXES:
        folder = (resolved_root / rel_prefix.rstrip("/")).resolve()
        if not folder.is_dir() or not folder.is_relative_to(resolved_root):
            continue
        for p in sorted(folder.iterdir()):
            if p.is_symlink() or not p.is_file():
                continue
            name = p.name.lower()
            if not SAFE_COMPDATA_NAME_RE.match(name):
                continue
            rp = p.resolve()
            if not rp.is_relative_to(resolved_root):
                continue
            try:
                if rp.stat().st_size > MAX_COMPDATA_BYTES:
                    continue
                if name not in discovered:
                    discovered[name] = ("disco", f"{rel_prefix}{name}", rp.read_bytes())
            except OSError:
                continue

    # 2. Fallback: lê direto dos arquivos .big/.bh usando índice de assets
    try:
        index = get_game_index(conn)
    except Exception:
        index = None

    if index is not None:
        for name in KNOWN_COMPDATA_FILES:
            if name in discovered:
                continue
            candidates = [f"{pref}{name}" for pref in COMPDATA_SEARCH_PREFIXES]
            loc = index.lookup(*candidates)
            if loc is None:
                continue
            raw = _read_location_bytes(loc)
            if raw is not None and len(raw) <= MAX_COMPDATA_BYTES:
                discovered[name] = ("big", loc.virtual_path, raw)

    imported = 0
    for name, (origin, vpath, raw) in discovered.items():
        text = _decode_text(raw)
        existing = conn.execute(
            "SELECT is_modified FROM compdata_files WHERE filename = ?",
            (name,),
        ).fetchone()
        if existing is not None:
            if not force and int(existing["is_modified"]) == 1:
                continue
            if not force:
                continue
            conn.execute(
                """
                UPDATE compdata_files
                SET source_origin = ?, virtual_path = ?, original_content = ?, content = ?,
                    is_modified = 0, updated_at = datetime('now')
                WHERE filename = ?
                """,
                (origin, vpath, text, text, name),
            )
            imported += 1
        else:
            conn.execute(
                """
                INSERT INTO compdata_files
                    (filename, source_origin, virtual_path, original_content, content, is_modified)
                VALUES (?, ?, ?, ?, ?, 0)
                """,
                (name, origin, vpath, text, text),
            )
            imported += 1

    conn.commit()
    return {
        "ok": True,
        "importados": imported,
        "arquivos": list_compdata_files(conn),
        "mensagem": (
            f"{imported} arquivo(s) compdata carregado(s) do jogo."
            if imported > 0
            else (
                "Arquivos compdata já carregados no projeto."
                if discovered
                else "Nenhum arquivo compdata encontrado nos arquivos locais ou .big deste computador."
            )
        ),
    }


def list_compdata_files(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    ensure_compdata_tables(conn)
    rows = conn.execute(
        """
        SELECT filename, source_origin, virtual_path, length(content) AS tamanho,
               is_modified, updated_at, content
        FROM compdata_files
        ORDER BY filename ASC
        """
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        lines = len((r["content"] or "").splitlines())
        out.append(
            {
                "filename": str(r["filename"]),
                "source_origin": str(r["source_origin"]),
                "virtual_path": str(r["virtual_path"]),
                "tamanho": int(r["tamanho"] or 0),
                "linhas": lines,
                "is_modified": bool(r["is_modified"]),
                "updated_at": str(r["updated_at"]),
            }
        )
    return out


def get_compdata_file(conn: sqlite3.Connection, filename: str) -> dict[str, Any]:
    ensure_compdata_tables(conn)
    clean = _validate_filename(filename)
    row = conn.execute(
        "SELECT * FROM compdata_files WHERE filename = ?",
        (clean,),
    ).fetchone()
    if row is None:
        raise CompdataError(f"Arquivo '{clean}' não está carregado neste projeto.", status_code=404)
    content = str(row["content"] or "")
    return {
        "filename": str(row["filename"]),
        "source_origin": str(row["source_origin"]),
        "virtual_path": str(row["virtual_path"]),
        "original_content": str(row["original_content"] or ""),
        "content": content,
        "is_modified": bool(row["is_modified"]),
        "updated_at": str(row["updated_at"]),
        "parsed": _parse_structured(clean, content, conn),
    }


def save_compdata_file(
    conn: sqlite3.Connection,
    filename: str,
    content: str,
    *,
    source_origin: str = "manual",
) -> dict[str, Any]:
    ensure_compdata_tables(conn)
    clean = _validate_filename(filename)
    raw_bytes = content.encode("utf-8")
    if len(raw_bytes) > MAX_COMPDATA_BYTES:
        raise CompdataError("O conteúdo do arquivo excede o limite de 10 MB.")
    normalized = content.replace("\r\n", "\n")

    existing = conn.execute(
        "SELECT original_content FROM compdata_files WHERE filename = ?",
        (clean,),
    ).fetchone()
    if existing is None:
        conn.execute(
            """
            INSERT INTO compdata_files
                (filename, source_origin, virtual_path, original_content, content, is_modified, updated_at)
            VALUES (?, ?, ?, ?, ?, 1, datetime('now'))
            """,
            (clean, source_origin, f"data/compdata/{clean}", "", normalized),
        )
    else:
        orig_norm = str(existing["original_content"] or "").replace("\r\n", "\n")
        is_mod = 0 if normalized == orig_norm else 1
        conn.execute(
            """
            UPDATE compdata_files
            SET content = ?, is_modified = ?, updated_at = datetime('now')
            WHERE filename = ?
            """,
            (normalized, is_mod, clean),
        )

    conn.execute(
        "INSERT INTO audit_log (action, entity_type, message) VALUES ('edicao_compdata', 'compdata', ?)",
        (f"Arquivo compdata '{clean}' salvo no projeto.",),
    )
    conn.commit()
    return get_compdata_file(conn, clean)


def _split_csv_lines(content: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for raw_line in content.replace("\r\n", "\n").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        rows.append([part.strip() for part in line.split(",")])
    return rows


def _safe_int(val: str, default: int | None = None) -> int | None:
    try:
        return int(val.strip())
    except (ValueError, AttributeError):
        return default


def _parse_structured(
    filename: str,
    content: str,
    conn: sqlite3.Connection,
) -> dict[str, Any]:
    rows = _split_csv_lines(content)

    if filename == "compobj.txt":
        items = []
        for idx, parts in enumerate(rows[:1000]):
            if len(parts) >= 5:
                items.append(
                    {
                        "linha": idx,
                        "id": _safe_int(parts[0]),
                        "level": _safe_int(parts[1]),
                        "shortname": parts[2],
                        "name": parts[3],
                        "parentid": _safe_int(parts[4]),
                    }
                )
        return {"tipo": "compobj", "total": len(rows), "itens": items}

    if filename == "settings.txt":
        items = []
        for idx, parts in enumerate(rows[:1500]):
            if len(parts) >= 3:
                key = parts[1]
                items.append(
                    {
                        "linha": idx,
                        "compobjid": _safe_int(parts[0]),
                        "key": key,
                        "label": SETTING_LABELS.get(key.lower(), ""),
                        "value": parts[2],
                    }
                )
        return {"tipo": "settings", "total": len(rows), "itens": items}

    if filename == "schedule.txt":
        items = []
        for idx, parts in enumerate(rows[:1500]):
            if len(parts) >= 6:
                items.append(
                    {
                        "linha": idx,
                        "compobjid": _safe_int(parts[0]),
                        "day": _safe_int(parts[1]),
                        "round": _safe_int(parts[2]),
                        "min_teams": _safe_int(parts[3]),
                        "max_teams": _safe_int(parts[4]),
                        "time": parts[5],
                    }
                )
        return {"tipo": "schedule", "total": len(rows), "itens": items}

    if filename == "advancement.txt":
        items = []
        for idx, parts in enumerate(rows[:1500]):
            if len(parts) >= 4:
                items.append(
                    {
                        "linha": idx,
                        "source_comp": _safe_int(parts[0]),
                        "source_slot": _safe_int(parts[1]),
                        "dest_comp": _safe_int(parts[2]),
                        "dest_slot": _safe_int(parts[3]),
                    }
                )
        return {"tipo": "advancement", "total": len(rows), "itens": items}

    if filename == "initteams.txt":
        team_names: dict[int, str] = {}
        try:
            for tr in conn.execute("SELECT teamid, teamname FROM teams").fetchall():
                team_names[int(tr["teamid"])] = str(tr["teamname"])
        except sqlite3.Error:
            pass
        items = []
        for idx, parts in enumerate(rows[:1500]):
            if len(parts) >= 3:
                tid = _safe_int(parts[2])
                items.append(
                    {
                        "linha": idx,
                        "compobjid": _safe_int(parts[0]),
                        "slot": _safe_int(parts[1]),
                        "teamid": tid,
                        "teamname": team_names.get(tid, "") if tid is not None else "",
                        "valido": tid in team_names if tid is not None else False,
                    }
                )
        return {"tipo": "initteams", "total": len(rows), "itens": items}

    return {"tipo": "raw", "total": len(rows), "itens": []}


def shift_schedule_days(
    conn: sqlite3.Connection,
    *,
    day_delta: int,
    compobjid: int | None = None,
) -> dict[str, Any]:
    """Desloca os dias do calendário (`schedule.txt`) em `+N` ou `-N` dias (limitado a 0..365)."""
    ensure_compdata_tables(conn)
    if day_delta == 0 or abs(day_delta) > 180:
        raise CompdataError("Informe um deslocamento entre -180 e +180 dias (diferente de zero).")

    row = conn.execute(
        "SELECT content FROM compdata_files WHERE filename = 'schedule.txt'"
    ).fetchone()
    if row is None:
        raise CompdataError("Arquivo 'schedule.txt' não carregado no projeto.", status_code=404)

    new_lines: list[str] = []
    changed = 0
    for raw_line in str(row["content"] or "").replace("\r\n", "\n").splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            new_lines.append(raw_line)
            continue
        parts = [p.strip() for p in stripped.split(",")]
        if len(parts) >= 6:
            cid = _safe_int(parts[0])
            day = _safe_int(parts[1])
            if day is not None and (compobjid is None or cid == compobjid):
                new_day = max(0, min(365, day + day_delta))
                if new_day != day:
                    parts[1] = str(new_day)
                    changed += 1
                new_lines.append(",".join(parts))
                continue
        new_lines.append(raw_line)

    updated = save_compdata_file(conn, "schedule.txt", "\n".join(new_lines))
    updated["rodadas_alteradas"] = changed
    return updated


def validate_compdata(conn: sqlite3.Connection) -> dict[str, Any]:
    """Valida consistência entre arquivos `compdata`, clubes (`teams`) e ligas (`leagues`)."""
    ensure_compdata_tables(conn)
    rows = conn.execute("SELECT filename, content FROM compdata_files").fetchall()
    files_map = {str(r["filename"]): str(r["content"] or "") for r in rows}

    if not files_map:
        return {
            "carregado": False,
            "resumo": {"erros": 0, "avisos": 0, "arquivos_verificados": 0},
            "diagnosticos": [],
        }

    diagnosticos: list[dict[str, Any]] = []

    valid_teams: set[int] = set()
    try:
        valid_teams = {int(r[0]) for r in conn.execute("SELECT teamid FROM teams").fetchall()}
    except sqlite3.Error:
        pass

    valid_leagues: set[int] = set()
    try:
        valid_leagues = {int(r[0]) for r in conn.execute("SELECT leagueid FROM leagues").fetchall()}
    except sqlite3.Error:
        pass

    # 1. compobj.txt
    comp_ids: set[int] = set()
    compobj_rows = _split_csv_lines(files_map.get("compobj.txt", ""))
    for parts in compobj_rows:
        if len(parts) >= 5:
            cid = _safe_int(parts[0])
            if cid is not None:
                comp_ids.add(cid)
    for idx, parts in enumerate(compobj_rows, start=1):
        if len(parts) >= 5:
            cid = _safe_int(parts[0])
            pid = _safe_int(parts[4])
            if pid is not None and pid > 0 and comp_ids and pid not in comp_ids:
                diagnosticos.append(
                    {
                        "severidade": "erro",
                        "arquivo": "compobj.txt",
                        "codigo": "COMPOBJ_PARENT_ORFAO",
                        "mensagem": f"Competição {cid} (linha {idx}) aponta para parentid {pid} inexistente.",
                    }
                )

    # 2. advancement.txt
    for idx, parts in enumerate(_split_csv_lines(files_map.get("advancement.txt", "")), start=1):
        if len(parts) >= 4 and comp_ids:
            src_c = _safe_int(parts[0])
            dst_c = _safe_int(parts[2])
            if src_c is not None and src_c not in comp_ids:
                diagnosticos.append(
                    {
                        "severidade": "erro",
                        "arquivo": "advancement.txt",
                        "codigo": "ADV_ORIGEM_INVALIDA",
                        "mensagem": f"Linha {idx}: origem {src_c} não existe em compobj.txt.",
                    }
                )
            if dst_c is not None and dst_c not in comp_ids:
                diagnosticos.append(
                    {
                        "severidade": "erro",
                        "arquivo": "advancement.txt",
                        "codigo": "ADV_DESTINO_INVALIDO",
                        "mensagem": f"Linha {idx}: destino {dst_c} não existe em compobj.txt.",
                    }
                )

    # 3. initteams.txt vs teams
    teams_per_comp: dict[int, int] = {}
    for idx, parts in enumerate(_split_csv_lines(files_map.get("initteams.txt", "")), start=1):
        if len(parts) >= 3:
            cid = _safe_int(parts[0])
            tid = _safe_int(parts[2])
            if cid is not None:
                teams_per_comp[cid] = teams_per_comp.get(cid, 0) + 1
            if tid is not None and valid_teams and tid not in valid_teams:
                diagnosticos.append(
                    {
                        "severidade": "erro",
                        "arquivo": "initteams.txt",
                        "codigo": "INITTEAMS_CLUBE_INEXISTENTE",
                        "mensagem": f"Linha {idx}: clube ID {tid} (competição {cid}) não existe na tabela teams do projeto.",
                    }
                )

    # 4. settings.txt vs initteams contagem
    for idx, parts in enumerate(_split_csv_lines(files_map.get("settings.txt", "")), start=1):
        if len(parts) >= 3:
            cid = _safe_int(parts[0])
            key = parts[1].lower()
            if key == "num_teams" and cid is not None and cid in teams_per_comp:
                expected = _safe_int(parts[2])
                actual = teams_per_comp[cid]
                if expected is not None and expected != actual:
                    diagnosticos.append(
                        {
                            "severidade": "aviso",
                            "arquivo": "settings.txt",
                            "codigo": "NUM_TEAMS_DIVERGENTE",
                            "mensagem": f"Competição {cid}: num_teams={expected}, mas initteams.txt lista {actual} time(s).",
                        }
                    )

    # 5. schedule.txt (dias inválidos, min > max, sobreposição)
    seen_slots: set[tuple[int, int, int]] = set()
    for idx, parts in enumerate(_split_csv_lines(files_map.get("schedule.txt", "")), start=1):
        if len(parts) >= 6:
            cid = _safe_int(parts[0])
            day = _safe_int(parts[1])
            rnd = _safe_int(parts[2])
            min_t = _safe_int(parts[3])
            max_t = _safe_int(parts[4])
            if day is None or day < 0 or day > 365:
                diagnosticos.append(
                    {
                        "severidade": "erro",
                        "arquivo": "schedule.txt",
                        "codigo": "SCHEDULE_DIA_INVALIDO",
                        "mensagem": f"Linha {idx}: dia {parts[1]} fora da faixa válida (0–365).",
                    }
                )
            if min_t is not None and max_t is not None and min_t > max_t:
                diagnosticos.append(
                    {
                        "severidade": "erro",
                        "arquivo": "schedule.txt",
                        "codigo": "SCHEDULE_FAIXA_TIMES",
                        "mensagem": f"Linha {idx}: min_teams ({min_t}) maior que max_teams ({max_t}).",
                    }
                )
            if cid is not None and day is not None and rnd is not None:
                key_slot = (cid, day, rnd)
                if key_slot in seen_slots:
                    diagnosticos.append(
                        {
                            "severidade": "aviso",
                            "arquivo": "schedule.txt",
                            "codigo": "SCHEDULE_SOBREPOSICAO",
                            "mensagem": f"Competição {cid}: rodada {rnd} duplicada no dia {day}.",
                        }
                    )
                else:
                    seen_slots.add(key_slot)

    # 6. compids.txt vs leagues (quando aplicável)
    for idx, parts in enumerate(_split_csv_lines(files_map.get("compids.txt", "")), start=1):
        if len(parts) >= 1 and valid_leagues:
            lid = _safe_int(parts[0])
            if lid is not None and lid not in valid_leagues:
                diagnosticos.append(
                    {
                        "severidade": "aviso",
                        "arquivo": "compids.txt",
                        "codigo": "COMPIDS_LIGA_AUSENTE",
                        "mensagem": f"Linha {idx}: ID de competição/liga {lid} não encontrado nas ligas do projeto.",
                    }
                )

    erros = sum(1 for d in diagnosticos if d["severidade"] == "erro")
    avisos = sum(1 for d in diagnosticos if d["severidade"] == "aviso")
    return {
        "carregado": True,
        "resumo": {
            "erros": erros,
            "avisos": avisos,
            "arquivos_verificados": len(files_map),
        },
        "diagnosticos": diagnosticos[:200],
    }


def _create_compdata_backup_dir(backup_root: Path, project_id: str) -> tuple[str, Path]:
    if not SAFE_PROJECT_ID_RE.match(project_id):
        raise CompdataError("Projeto inválido.")
    proj_root = (backup_root / project_id).resolve()
    proj_root.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    bid = f"compdata_{ts}"
    suffix = 1
    while (proj_root / bid).exists():
        bid = f"compdata_{ts}_{suffix}"
        suffix += 1
    target = (proj_root / bid).resolve()
    if not target.is_relative_to(proj_root):
        raise CompdataError("Diretório de backup inválido.", status_code=403)
    target.mkdir(parents=True, exist_ok=True)
    return bid, target


def apply_compdata_to_game(
    conn: sqlite3.Connection,
    *,
    project_id: str,
    backup_root: Path,
) -> dict[str, Any]:
    """Grava os arquivos `compdata/*.txt` modificados no jogo com backup SHA-256 e rollback."""
    ensure_compdata_tables(conn)
    if not SAFE_PROJECT_ID_RE.match(project_id):
        raise CompdataError("Projeto inválido.")

    mod_rows = conn.execute(
        "SELECT filename, content FROM compdata_files WHERE is_modified = 1 ORDER BY filename ASC"
    ).fetchall()
    if not mod_rows:
        return {
            "ok": True,
            "aplicados": 0,
            "backup_id": None,
            "mensagem": "Nenhum arquivo compdata pendente para gravar no jogo.",
        }

    game_dir = find_game_dir(conn)
    if game_dir is None or not game_dir.is_dir():
        raise CompdataError("Pasta do FIFA 14 não encontrada neste computador.", status_code=404)
    resolved_game = game_dir.resolve()
    subdir = _detect_target_subdir(resolved_game)
    target_dir = (resolved_game / subdir).resolve()
    if not target_dir.is_relative_to(resolved_game):
        raise CompdataError("Diretório de destino inválido.", status_code=403)
    target_dir.mkdir(parents=True, exist_ok=True)

    backup_id, backup_dir = _create_compdata_backup_dir(backup_root, project_id)
    files_dir = backup_dir / "files"
    files_dir.mkdir(parents=True, exist_ok=True)

    manifest_entries: list[dict[str, Any]] = []
    staged: list[tuple[str, Path, bytes, dict[str, Any]]] = []

    for idx, r in enumerate(mod_rows):
        fname = _validate_filename(str(r["filename"]))
        target = (target_dir / fname).resolve()
        if not target.is_relative_to(resolved_game):
            continue
        payload = str(r["content"] or "").replace("\r\n", "\n").encode("utf-8")
        if target.is_file():
            bkp_rel = f"files/{idx}_{fname}"
            bkp_file = (backup_dir / bkp_rel).resolve()
            shutil.copy2(target, bkp_file)
            entry = {
                "rel_path": target.relative_to(resolved_game).as_posix(),
                "backup_file": bkp_rel,
                "is_new": False,
                "sha256_before": sha256_file(bkp_file),
            }
        else:
            entry = {
                "rel_path": target.relative_to(resolved_game).as_posix(),
                "backup_file": None,
                "is_new": True,
                "sha256_before": None,
            }
        manifest_entries.append(entry)
        staged.append((fname, target, payload, entry))

    manifest = {
        "backup_id": backup_id,
        "kind": "compdata",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "game_dir": str(resolved_game),
        "target_subdir": subdir,
        "entries": manifest_entries,
    }
    (backup_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    applied_entries: list[dict[str, Any]] = []
    try:
        for _fname, target, payload, entry in staged:
            tmp_path = target.with_suffix(target.suffix + ".tmp_studio")
            tmp_path.write_bytes(payload)
            atomic_replace_file(tmp_path, target)
            applied_entries.append(entry)
    except OSError as exc:
        for entry in reversed(applied_entries):
            t_path = (resolved_game / entry["rel_path"]).resolve()
            if not t_path.is_relative_to(resolved_game):
                continue
            if entry["is_new"]:
                t_path.unlink(missing_ok=True)
            elif entry["backup_file"]:
                b_path = (backup_dir / entry["backup_file"]).resolve()
                if b_path.is_relative_to(backup_dir) and b_path.is_file():
                    shutil.copy2(b_path, t_path)
        raise CompdataError(f"Erro ao gravar compdata (rollback aplicado): {exc}", status_code=500) from exc

    for fname, _target, payload, _entry in staged:
        text = payload.decode("utf-8")
        conn.execute(
            "UPDATE compdata_files SET original_content = ?, is_modified = 0, updated_at = datetime('now') WHERE filename = ?",
            (text, fname),
        )

    invalidate_game_index_cache()
    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, message, details_json)
        VALUES ('aplicacao_compdata', 'compdata', ?, ?)
        """,
        (
            f"{len(staged)} arquivo(s) compdata gravado(s) em {subdir} (backup {backup_id}).",
            json.dumps({"backup_id": backup_id, "subdir": subdir, "arquivos": [s[0] for s in staged]}, ensure_ascii=False),
        ),
    )
    conn.commit()
    return {
        "ok": True,
        "aplicados": len(staged),
        "backup_id": backup_id,
        "pasta_destino": subdir,
        "mensagem": f"{len(staged)} arquivo(s) compdata gravado(s) com backup ({backup_id}). Execute o Regenerador .bh se ainda houver conflito.",
    }


def list_compdata_backups(backup_root: Path, project_id: str) -> list[dict[str, Any]]:
    if not SAFE_PROJECT_ID_RE.match(project_id):
        return []
    proj_root = (backup_root / project_id).resolve()
    if not proj_root.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for entry in sorted(proj_root.iterdir(), reverse=True):
        if not entry.is_dir() or not SAFE_BACKUP_ID_RE.match(entry.name):
            continue
        mf = entry / "manifest.json"
        if not mf.is_file():
            continue
        try:
            data = json.loads(mf.read_text(encoding="utf-8"))
            if data.get("kind") != "compdata":
                continue
            out.append(
                {
                    "backup_id": entry.name,
                    "created_at": data.get("created_at", ""),
                    "total_arquivos": len(data.get("entries", [])),
                    "target_subdir": data.get("target_subdir", ""),
                }
            )
        except (OSError, json.JSONDecodeError):
            continue
    return out


def restore_compdata_backup(
    conn: sqlite3.Connection,
    *,
    project_id: str,
    backup_root: Path,
    backup_id: str,
) -> dict[str, Any]:
    if not SAFE_PROJECT_ID_RE.match(project_id) or not SAFE_BACKUP_ID_RE.match(backup_id):
        raise CompdataError("Identificador de backup compdata inválido.")

    game_dir = find_game_dir(conn)
    if game_dir is None or not game_dir.is_dir():
        raise CompdataError("Pasta do FIFA 14 não encontrada neste computador.", status_code=404)
    resolved_game = game_dir.resolve()

    proj_root = (backup_root / project_id).resolve()
    bkp_dir = (proj_root / backup_id).resolve()
    if not bkp_dir.is_relative_to(proj_root) or not bkp_dir.is_dir():
        raise CompdataError("Backup compdata não encontrado.", status_code=404)

    mf = bkp_dir / "manifest.json"
    if not mf.is_file():
        raise CompdataError("Manifesto do backup compdata não encontrado.", status_code=404)
    try:
        data = json.loads(mf.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CompdataError("Manifesto do backup compdata corrompido.") from exc

    restored = 0
    removed_new = 0
    for entry in data.get("entries", []):
        rel_path = str(entry.get("rel_path") or "")
        if not rel_path.lower().endswith(".txt"):
            continue
        target = (resolved_game / rel_path).resolve()
        if not target.is_relative_to(resolved_game):
            continue
        if entry.get("is_new"):
            if target.is_file():
                target.unlink(missing_ok=True)
                removed_new += 1
            continue
        bkp_rel = str(entry.get("backup_file") or "")
        if not bkp_rel:
            continue
        src = (bkp_dir / bkp_rel).resolve()
        if not src.is_relative_to(bkp_dir) or not src.is_file():
            continue
        expected_sha = entry.get("sha256_before")
        if expected_sha and sha256_file(src) != expected_sha:
            raise CompdataError(
                f"Integridade do backup falhou para '{rel_path}'. Restauração cancelada."
            )
        tmp_path = target.with_suffix(target.suffix + ".tmp_restore")
        shutil.copy2(src, tmp_path)
        atomic_replace_file(tmp_path, target)
        restored += 1

    invalidate_game_index_cache()
    conn.execute(
        "INSERT INTO audit_log (action, entity_type, message) VALUES ('restauracao_compdata', 'compdata', ?)",
        (f"Backup compdata '{backup_id}' restaurado ({restored} restaurado(s), {removed_new} removido(s)).",),
    )
    conn.commit()
    return {
        "ok": True,
        "backup_id": backup_id,
        "restaurados": restored,
        "removidos": removed_new,
    }
