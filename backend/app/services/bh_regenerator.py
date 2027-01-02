"""Regenerador completo de arquivos `.bh` para FIFA 14 PC (estilo i68 / FHL-BH-Editor).

Recursos:
  - Inspeciona todos os pares `.big` / `.bh` em `Game/`, `Game/data/` e `Game/dlc/`.
  - Detecta entradas conflitantes com arquivos soltos em `Game/data/`, entradas
    corrompidas/fora dos limites do `.big`, hashes duplicados e `.big` sem `.bh`.
  - Regenera com segurança preservando o cabeçalho/layout original (ou reconstruindo
    do TOC `BIGF`/`BIG4` quando solicitado), com backup SHA-256, troca atômica e
    restauração rápida (rollback).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import struct
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.app.core.safety import atomic_replace_file, sha256_file
from backend.app.services.fifa14_assets import (
    _candidate_ea_hashes,
    _detect_bh_layout,
    _ea_hash,
    _find_matching_bh,
    find_game_dir,
    invalidate_game_index_cache,
)

MAX_BH_BYTES = 50 * 1024 * 1024
MAX_BH_ENTRIES = 400_000
MAX_LOOSE_FILES = 200_000
MAX_BIG_TOC_BYTES = 64 * 1024 * 1024
SAFE_BACKUP_ID_RE = re.compile(r"^bh_\d{8}_\d{6}(?:_\d+)?$")
SAFE_PROJECT_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")


class BhRegeneratorError(RuntimeError):
    """Erro durante análise, regeneração ou restauração de arquivos `.bh`."""

    def __init__(self, mensagem: str, status_code: int = 422) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_code = status_code


def _is_confined_regular_file(path: Path, root: Path) -> bool:
    try:
        if path.is_symlink():
            return False
        resolved = path.resolve()
        return resolved.is_relative_to(root) and resolved.is_file()
    except OSError:
        return False


def _discover_archives(game_dir: Path) -> list[dict[str, Any]]:
    """Encontra todos os arquivos `.bh` e `.big` dentro de `game_dir`."""
    resolved_root = game_dir.resolve()
    search_bases = [resolved_root, resolved_root / "data"]
    bh_map: dict[Path, Path] = {}
    big_files: list[Path] = []
    seen_big: set[Path] = set()

    def _collect_dir(base: Path, recursive: bool) -> None:
        if not base.is_dir():
            return
        iterator = base.rglob("*") if recursive else base.iterdir()
        for p in sorted(iterator):
            try:
                if p.is_symlink() or not p.is_file():
                    continue
                rp = p.resolve()
                if not rp.is_relative_to(resolved_root):
                    continue
            except OSError:
                continue
            suf = rp.suffix.lower()
            if suf == ".big" and rp not in seen_big:
                seen_big.add(rp)
                big_files.append(rp)
            elif suf == ".bh":
                bh_map[rp] = rp

    for base in search_bases:
        _collect_dir(base, recursive=False)
    dlc_dir = resolved_root / "dlc"
    if dlc_dir.is_dir():
        _collect_dir(dlc_dir, recursive=True)

    pairs: list[dict[str, Any]] = []
    used_bh: set[Path] = set()

    for big_path in big_files:
        bh_path = _find_matching_bh(big_path)
        if bh_path is not None and _is_confined_regular_file(bh_path, resolved_root):
            bh_resolved = bh_path.resolve()
            used_bh.add(bh_resolved)
        else:
            bh_resolved = None
        pairs.append({"big_path": big_path, "bh_path": bh_resolved})

    for bh_path in sorted(bh_map.values()):
        if bh_path not in used_bh:
            pairs.append({"big_path": None, "bh_path": bh_path})

    return pairs


def _scan_loose_files(
    game_dir: Path,
    *,
    ignore_db: bool = True,
) -> tuple[list[str], dict[str, int]]:
    """Lista arquivos soltos em `Game/data/` (caminhos virtuais normalizados) e conta por pasta."""
    resolved_root = game_dir.resolve()
    data_dir = (resolved_root / "data").resolve()
    if not data_dir.is_dir() or not data_dir.is_relative_to(resolved_root):
        return [], {}

    vpaths: list[str] = []
    by_folder: dict[str, int] = {}
    scanned = 0

    for root_str, dirs, files in os.walk(data_dir, followlinks=False):
        root_p = Path(root_str)
        # Evita descer em links simbólicos
        dirs[:] = sorted(d for d in dirs if not (root_p / d).is_symlink())
        for fname in sorted(files):
            scanned += 1
            if scanned > MAX_LOOSE_FILES:
                break
            fpath = root_p / fname
            if fpath.is_symlink():
                continue
            suf = fpath.suffix.lower()
            if suf in (".big", ".bh", ".tmp", ".bak"):
                continue
            try:
                rel = fpath.resolve().relative_to(resolved_root)
            except (OSError, ValueError):
                continue
            vpath = rel.as_posix().lower()
            if ignore_db and (vpath == "data/db" or vpath.startswith("data/db/")):
                continue
            parts = vpath.split("/")
            bucket = parts[1] if len(parts) > 2 else "raiz"
            by_folder[bucket] = by_folder.get(bucket, 0) + 1
            vpaths.append(vpath)
        if scanned > MAX_LOOSE_FILES:
            break

    return vpaths, by_folder


def _build_loose_hash_map(vpaths: list[str]) -> dict[int, str]:
    hash_map: dict[int, str] = {}
    for vp in vpaths:
        for h in _candidate_ea_hashes(vp):
            hash_map.setdefault(h, vp)
    return hash_map


def _parse_bh_header(bh_bytes: bytes) -> dict[str, Any] | None:
    if len(bh_bytes) < 4:
        return None
    if len(bh_bytes) >= 16 and bh_bytes[:4] in (b"BIG4", b"BIGF", b"BINF"):
        start = 16
        count_off = 8
        count_le = struct.unpack_from("<I", bh_bytes, count_off)[0]
        count_be = struct.unpack_from(">I", bh_bytes, count_off)[0]
        if 0 <= count_le <= MAX_BH_ENTRIES and start + count_le * 12 == len(bh_bytes):
            return {
                "start": start,
                "count_off": count_off,
                "count": count_le,
                "endian": "<",
                "magic": bh_bytes[:4].decode("ascii", errors="ignore"),
                "exact": True,
            }
        if 0 <= count_be <= MAX_BH_ENTRIES and start + count_be * 12 == len(bh_bytes):
            return {
                "start": start,
                "count_off": count_off,
                "count": count_be,
                "endian": ">",
                "magic": bh_bytes[:4].decode("ascii", errors="ignore"),
                "exact": True,
            }
        # Tolerância para cabeçalho com contagem divergente do tamanho real
        rem = len(bh_bytes) - start
        if rem >= 0 and rem % 12 == 0 and rem // 12 <= MAX_BH_ENTRIES:
            return {
                "start": start,
                "count_off": count_off,
                "count": rem // 12,
                "endian": "<",
                "magic": bh_bytes[:4].decode("ascii", errors="ignore"),
                "exact": False,
                "header_count": count_le,
            }
        return None

    start = 4
    count_off = 0
    count_le = struct.unpack_from("<I", bh_bytes, count_off)[0]
    count_be = struct.unpack_from(">I", bh_bytes, count_off)[0]
    if 0 <= count_le <= MAX_BH_ENTRIES and start + count_le * 12 == len(bh_bytes):
        return {
            "start": start,
            "count_off": count_off,
            "count": count_le,
            "endian": "<",
            "magic": "RAW",
            "exact": True,
        }
    if 0 <= count_be <= MAX_BH_ENTRIES and start + count_be * 12 == len(bh_bytes):
        return {
            "start": start,
            "count_off": count_off,
            "count": count_be,
            "endian": ">",
            "magic": "RAW",
            "exact": True,
        }
    return None


def _parse_big_toc(big_path: Path) -> list[tuple[str, int, int]] | None:
    """Lê entradas `(vpath, offset, size)` do TOC interno de um arquivo `.big` (`BIGF`/`BIG4`)."""
    try:
        file_size = big_path.stat().st_size
        if file_size < 16:
            return None
        with big_path.open("rb") as f:
            header = f.read(16)
            if header[:4] not in (b"BIGF", b"BIG4"):
                return None
            count_be, first_off_be = struct.unpack(">II", header[8:16])
            count_le, first_off_le = struct.unpack("<II", header[8:16])
            if 0 < count_be <= MAX_BH_ENTRIES and 16 <= first_off_be <= min(file_size, MAX_BIG_TOC_BYTES):
                count, toc_limit, endian = count_be, first_off_be, ">"
            elif 0 < count_le <= MAX_BH_ENTRIES and 16 <= first_off_le <= min(file_size, MAX_BIG_TOC_BYTES):
                count, toc_limit, endian = count_le, first_off_le, "<"
            else:
                return None
            toc_bytes = f.read(max(0, toc_limit - 16))
    except OSError:
        return None

    entries: list[tuple[str, int, int]] = []
    pos = 0
    toc_len = len(toc_bytes)
    for _ in range(count):
        if pos + 9 > toc_len:
            break
        entry_off, entry_size = struct.unpack_from(f"{endian}II", toc_bytes, pos)
        pos += 8
        nul = toc_bytes.find(b"\x00", pos)
        if nul < 0:
            break
        raw_name = toc_bytes[pos:nul].decode("latin1", errors="ignore")
        pos = nul + 1
        if entry_size <= 0 or entry_off + entry_size > file_size:
            continue
        vpath = raw_name.strip().lstrip("/\\").lower().replace("\\", "/")
        if not vpath:
            continue
        entries.append((vpath, entry_off, entry_size))
    return entries


def _build_bh_from_big_toc(
    big_path: Path,
    loose_hashes: dict[int, str],
    *,
    remove_conflicts: bool = True,
) -> tuple[bytes, int, int] | None:
    """Constrói um arquivo `.bh` (formato `BINF` 16 bytes + `<III`) a partir do TOC do `.big`."""
    toc = _parse_big_toc(big_path)
    if toc is None:
        return None

    # Usa shift << 4 apenas se algum offset for grande demais ou desalinhado for compatível
    needs_shift = any(off > 0xFFFFFFFF for _vp, off, _sz in toc)
    if needs_shift and any((off & 0xF) != 0 for _vp, off, _sz in toc):
        needs_shift = False
    shift = 4 if needs_shift else 0

    seen_hashes: set[int] = set()
    records = bytearray()
    conflicts_skipped = 0
    kept = 0

    for vpath, off, size in toc:
        norm = vpath
        if not norm.startswith("data/") and norm.startswith(("ui/", "sceneassets/", "loc/")):
            norm_check = f"data/{norm}"
        else:
            norm_check = norm
        if remove_conflicts and any(h in loose_hashes for h in _candidate_ea_hashes(norm_check)):
            conflicts_skipped += 1
            continue
        # Hash EA padrão usado pelo FIFA 14 / i68 Regenerator
        h = _ea_hash(norm, 5381, False)
        if h in seen_hashes:
            continue
        seen_hashes.add(h)
        enc_off = off >> shift
        if enc_off > 0xFFFFFFFF or size > 0xFFFFFFFF:
            continue
        records.extend(struct.pack("<III", h, enc_off, size))
        kept += 1

    header = bytearray(16)
    header[0:4] = b"BINF"
    struct.pack_into("<I", header, 8, kept)
    struct.pack_into("<I", header, 12, shift)
    return bytes(header) + bytes(records), kept, conflicts_skipped


def _inspect_single_pair(
    game_dir: Path,
    big_path: Path | None,
    bh_path: Path | None,
    loose_hashes: dict[int, str],
) -> dict[str, Any]:
    rel_bh = bh_path.relative_to(game_dir).as_posix() if bh_path else None
    rel_big = big_path.relative_to(game_dir).as_posix() if big_path else None
    big_size = big_path.stat().st_size if (big_path and big_path.is_file()) else 0
    has_big_toc = False
    if big_path is not None and big_path.is_file():
        try:
            with big_path.open("rb") as f:
                has_big_toc = f.read(4) in (b"BIGF", b"BIG4")
        except OSError:
            has_big_toc = False

    if bh_path is None:
        return {
            "nome": big_path.with_suffix(".bh").name if big_path else "desconhecido.bh",
            "rel_bh": big_path.with_suffix(".bh").relative_to(game_dir).as_posix() if big_path else "",
            "rel_big": rel_big,
            "status": "sem_bh",
            "magic": None,
            "endian": None,
            "shift_bits": 0,
            "total_entradas": 0,
            "conflitos_soltos": 0,
            "corrompidas": 0,
            "duplicadas": 0,
            "tem_toc_big": has_big_toc,
            "big_bytes": big_size,
            "bh_bytes": 0,
            "exemplos_conflitos": [],
        }

    try:
        bh_size = bh_path.stat().st_size
        if bh_size > MAX_BH_BYTES:
            return {
                "nome": bh_path.name,
                "rel_bh": rel_bh,
                "rel_big": rel_big,
                "status": "muito_grande",
                "magic": None,
                "endian": None,
                "shift_bits": 0,
                "total_entradas": 0,
                "conflitos_soltos": 0,
                "corrompidas": 0,
                "duplicadas": 0,
                "tem_toc_big": has_big_toc,
                "big_bytes": big_size,
                "bh_bytes": bh_size,
                "exemplos_conflitos": [],
            }
        bh_bytes = bh_path.read_bytes()
    except OSError:
        return {
            "nome": bh_path.name,
            "rel_bh": rel_bh,
            "rel_big": rel_big,
            "status": "erro_leitura",
            "magic": None,
            "endian": None,
            "shift_bits": 0,
            "total_entradas": 0,
            "conflitos_soltos": 0,
            "corrompidas": 0,
            "duplicadas": 0,
            "tem_toc_big": has_big_toc,
            "big_bytes": big_size,
            "bh_bytes": 0,
            "exemplos_conflitos": [],
        }

    hdr = _parse_bh_header(bh_bytes)
    if hdr is None:
        return {
            "nome": bh_path.name,
            "rel_bh": rel_bh,
            "rel_big": rel_big,
            "status": "corrompido",
            "magic": bh_bytes[:4].decode("latin1", errors="ignore"),
            "endian": None,
            "shift_bits": 0,
            "total_entradas": 0,
            "conflitos_soltos": 0,
            "corrompidas": 0,
            "duplicadas": 0,
            "tem_toc_big": has_big_toc,
            "big_bytes": big_size,
            "bh_bytes": bh_size,
            "exemplos_conflitos": [],
        }

    start = int(hdr["start"])
    count = int(hdr["count"])
    endian = str(hdr["endian"])
    off_is_v1 = True
    shift_bits = 0
    if big_path is not None and big_size > 0 and count > 0:
        layout = _detect_bh_layout(bh_bytes, start, count, endian, big_path, big_size)
        if layout is not None:
            endian, off_is_v1, shift_bits = layout

    seen_hashes: set[int] = set()
    conflicts = 0
    corrupt = 0
    dups = 0
    sample_conflicts: list[str] = []

    for i in range(count):
        off = start + i * 12
        h, v1, v2 = struct.unpack_from(f"{endian}III", bh_bytes, off)
        raw_off, raw_size = (v1, v2) if off_is_v1 else (v2, v1)
        real_off = raw_off << shift_bits

        if h in loose_hashes:
            conflicts += 1
            if len(sample_conflicts) < 6:
                vp = loose_hashes[h]
                if vp not in sample_conflicts:
                    sample_conflicts.append(vp)

        if h in seen_hashes:
            dups += 1
        else:
            seen_hashes.add(h)

        if big_path is not None and big_size > 0:
            if raw_size <= 0 or real_off + raw_size > big_size:
                if not (shift_bits and raw_off + raw_size <= big_size and raw_size > 0):
                    corrupt += 1

    if not hdr.get("exact", True):
        status = "cabecalho_divergente"
    elif conflicts > 0 or corrupt > 0 or dups > 0:
        status = "precisa_regenerar"
    else:
        status = "ok"

    return {
        "nome": bh_path.name,
        "rel_bh": rel_bh,
        "rel_big": rel_big,
        "status": status,
        "magic": hdr["magic"],
        "endian": endian,
        "shift_bits": shift_bits,
        "total_entradas": count,
        "conflitos_soltos": conflicts,
        "corrompidas": corrupt,
        "duplicadas": dups,
        "tem_toc_big": has_big_toc,
        "big_bytes": big_size,
        "bh_bytes": bh_size,
        "exemplos_conflitos": sample_conflicts,
    }


def scan_bh_status(
    conn: sqlite3.Connection,
    *,
    ignore_db: bool = True,
) -> dict[str, Any]:
    """Executa diagnóstico completo de `.bh`, `.big` e arquivos soltos do FIFA 14."""
    game_dir = find_game_dir(conn)
    if game_dir is None or not game_dir.is_dir():
        return {
            "disponivel": False,
            "game_dir": None,
            "mensagem": "Pasta do FIFA 14 não encontrada neste computador.",
            "arquivos_soltos": 0,
            "soltos_por_pasta": {},
            "resumo": {
                "total_bh": 0,
                "total_entradas": 0,
                "conflitos_soltos": 0,
                "corrompidas": 0,
                "duplicadas": 0,
                "sem_bh": 0,
                "precisam_regenerar": 0,
            },
            "arquivos": [],
        }

    resolved_root = game_dir.resolve()
    vpaths, by_folder = _scan_loose_files(resolved_root, ignore_db=ignore_db)
    loose_hashes = _build_loose_hash_map(vpaths)
    pairs = _discover_archives(resolved_root)

    items = [
        _inspect_single_pair(resolved_root, p["big_path"], p["bh_path"], loose_hashes)
        for p in pairs
    ]

    resumo = {
        "total_bh": sum(1 for it in items if it["status"] != "sem_bh"),
        "total_entradas": sum(int(it["total_entradas"]) for it in items),
        "conflitos_soltos": sum(int(it["conflitos_soltos"]) for it in items),
        "corrompidas": sum(int(it["corrompidas"]) for it in items),
        "duplicadas": sum(int(it["duplicadas"]) for it in items),
        "sem_bh": sum(1 for it in items if it["status"] == "sem_bh"),
        "precisam_regenerar": sum(
            1 for it in items if it["status"] in ("precisa_regenerar", "corrompido", "cabecalho_divergente", "sem_bh")
        ),
    }

    return {
        "disponivel": True,
        "game_dir": str(resolved_root),
        "ignore_db": ignore_db,
        "arquivos_soltos": len(vpaths),
        "soltos_por_pasta": by_folder,
        "resumo": resumo,
        "arquivos": items,
    }


def _create_bh_backup_dir(backup_root: Path, project_id: str) -> tuple[str, Path]:
    if not SAFE_PROJECT_ID_RE.match(project_id):
        raise BhRegeneratorError("Projeto inválido.")
    proj_root = (backup_root / project_id).resolve()
    proj_root.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    bid = f"bh_{ts}"
    suffix = 1
    while (proj_root / bid).exists():
        bid = f"bh_{ts}_{suffix}"
        suffix += 1
    target = (proj_root / bid).resolve()
    if not target.is_relative_to(proj_root):
        raise BhRegeneratorError("Diretório de backup inválido.", status_code=403)
    target.mkdir(parents=True, exist_ok=True)
    return bid, target


def regenerate_bh_files(
    conn: sqlite3.Connection,
    *,
    project_id: str,
    backup_root: Path,
    ignore_db: bool = True,
    remove_conflicts: bool = True,
    remove_corrupt: bool = True,
    remove_duplicates: bool = True,
    rebuild_from_big: bool = False,
) -> dict[str, Any]:
    """Regenera arquivos `.bh` com backup verificado por SHA-256 e troca atômica."""
    if not SAFE_PROJECT_ID_RE.match(project_id):
        raise BhRegeneratorError("Projeto inválido.")

    game_dir = find_game_dir(conn)
    if game_dir is None or not game_dir.is_dir():
        raise BhRegeneratorError("Pasta do FIFA 14 não encontrada neste computador.", status_code=404)

    resolved_root = game_dir.resolve()
    vpaths, _by_folder = _scan_loose_files(resolved_root, ignore_db=ignore_db)
    loose_hashes = _build_loose_hash_map(vpaths)
    pairs = _discover_archives(resolved_root)

    staged: list[dict[str, Any]] = []
    totais = {
        "arquivos_alterados": 0,
        "arquivos_criados": 0,
        "conflitos_removidos": 0,
        "corrompidas_removidas": 0,
        "duplicadas_removidas": 0,
        "reconstruidos_do_big": 0,
    }

    for pair in pairs:
        big_path: Path | None = pair["big_path"]
        bh_path: Path | None = pair["bh_path"]
        big_size = big_path.stat().st_size if (big_path and big_path.is_file()) else 0

        # Caso 1: .big sem .bh ou reconstrução completa solicitada
        if (bh_path is None or rebuild_from_big) and big_path is not None:
            rebuilt = _build_bh_from_big_toc(
                big_path,
                loose_hashes,
                remove_conflicts=remove_conflicts,
            )
            if rebuilt is not None:
                new_bytes, kept_n, skipped_conflicts = rebuilt
                target_bh = (bh_path or big_path.with_suffix(".bh")).resolve()
                if not target_bh.is_relative_to(resolved_root):
                    continue
                old_bytes = target_bh.read_bytes() if target_bh.is_file() else None
                if old_bytes != new_bytes:
                    rel_bh = target_bh.relative_to(resolved_root).as_posix()
                    staged.append(
                        {
                            "target": target_bh,
                            "rel_bh": rel_bh,
                            "is_new": old_bytes is None,
                            "new_bytes": new_bytes,
                            "acao": "criado_do_big" if old_bytes is None else "reconstruido_do_big",
                            "entradas_finais": kept_n,
                            "conflitos_removidos": skipped_conflicts,
                            "corrompidas_removidas": 0,
                            "duplicadas_removidas": 0,
                        }
                    )
                    totais["reconstruidos_do_big"] += 1
                    totais["conflitos_removidos"] += skipped_conflicts
                    if old_bytes is None:
                        totais["arquivos_criados"] += 1
                    else:
                        totais["arquivos_alterados"] += 1
                continue

        if bh_path is None or not _is_confined_regular_file(bh_path, resolved_root):
            continue

        try:
            if bh_path.stat().st_size > MAX_BH_BYTES:
                continue
            bh_bytes = bh_path.read_bytes()
        except OSError:
            continue

        hdr = _parse_bh_header(bh_bytes)
        if hdr is None:
            continue

        start = int(hdr["start"])
        count_off = int(hdr["count_off"])
        count = int(hdr["count"])
        endian = str(hdr["endian"])
        off_is_v1 = True
        shift_bits = 0
        if big_path is not None and big_size > 0 and count > 0:
            layout = _detect_bh_layout(bh_bytes, start, count, endian, big_path, big_size)
            if layout is not None:
                endian, off_is_v1, shift_bits = layout

        kept_buf = bytearray(bh_bytes[:start])
        seen_hashes: set[int] = set()
        rem_conf = 0
        rem_corr = 0
        rem_dup = 0

        for i in range(count):
            off = start + i * 12
            rec = bh_bytes[off : off + 12]
            h, v1, v2 = struct.unpack_from(f"{endian}III", rec, 0)
            raw_off, raw_size = (v1, v2) if off_is_v1 else (v2, v1)
            real_off = raw_off << shift_bits

            if remove_conflicts and h in loose_hashes:
                rem_conf += 1
                continue

            if remove_corrupt and big_path is not None and big_size > 0:
                bad = raw_size <= 0 or real_off + raw_size > big_size
                if bad and shift_bits and raw_size > 0 and raw_off + raw_size <= big_size:
                    bad = False
                if bad:
                    rem_corr += 1
                    continue

            if remove_duplicates:
                if h in seen_hashes:
                    rem_dup += 1
                    continue
                seen_hashes.add(h)

            kept_buf.extend(rec)

        header_fixed = not hdr.get("exact", True)
        if rem_conf == 0 and rem_corr == 0 and rem_dup == 0 and not header_fixed:
            continue

        kept_count = (len(kept_buf) - start) // 12
        struct.pack_into(f"{endian}I", kept_buf, count_off, kept_count)
        rel_bh = bh_path.relative_to(resolved_root).as_posix()
        staged.append(
            {
                "target": bh_path,
                "rel_bh": rel_bh,
                "is_new": False,
                "new_bytes": bytes(kept_buf),
                "acao": "limpo_reconciliado",
                "entradas_finais": kept_count,
                "conflitos_removidos": rem_conf,
                "corrompidas_removidas": rem_corr,
                "duplicadas_removidas": rem_dup,
            }
        )
        totais["arquivos_alterados"] += 1
        totais["conflitos_removidos"] += rem_conf
        totais["corrompidas_removidas"] += rem_corr
        totais["duplicadas_removidas"] += rem_dup

    if not staged:
        return {
            "ok": True,
            "alterado": False,
            "backup_id": None,
            "resumo": totais,
            "detalhes": [],
            "mensagem": "Todos os arquivos .bh já estão sincronizados com os arquivos soltos.",
        }

    # Cria backup antes de tocar em qualquer arquivo do jogo
    backup_id, backup_dir = _create_bh_backup_dir(backup_root, project_id)
    manifest_entries: list[dict[str, Any]] = []
    files_dir = backup_dir / "files"
    files_dir.mkdir(parents=True, exist_ok=True)

    for idx, item in enumerate(staged):
        target: Path = item["target"]
        rel_bh: str = item["rel_bh"]
        if not item["is_new"] and target.is_file():
            bkp_rel = f"files/{idx}_{target.name}"
            bkp_file = (backup_dir / bkp_rel).resolve()
            shutil.copy2(target, bkp_file)
            manifest_entries.append(
                {
                    "rel_bh": rel_bh,
                    "backup_file": bkp_rel,
                    "is_new": False,
                    "sha256_before": sha256_file(bkp_file),
                }
            )
        else:
            manifest_entries.append(
                {
                    "rel_bh": rel_bh,
                    "backup_file": None,
                    "is_new": True,
                    "sha256_before": None,
                }
            )

    manifest = {
        "backup_id": backup_id,
        "kind": "bh_regen",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "game_dir": str(resolved_root),
        "entries": manifest_entries,
        "resumo": totais,
    }
    (backup_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # Aplica mudanças de forma atômica; se falhar no meio, restaura tudo do backup recém-criado
    applied_so_far: list[dict[str, Any]] = []
    try:
        for item, m_entry in zip(staged, manifest_entries):
            target = item["target"]
            tmp_path = target.with_suffix(target.suffix + ".tmp_studio")
            tmp_path.write_bytes(item["new_bytes"])
            atomic_replace_file(tmp_path, target)
            applied_so_far.append(m_entry)
    except OSError as exc:
        for m_entry in reversed(applied_so_far):
            t_path = (resolved_root / m_entry["rel_bh"]).resolve()
            if not t_path.is_relative_to(resolved_root):
                continue
            if m_entry["is_new"]:
                t_path.unlink(missing_ok=True)
            elif m_entry["backup_file"]:
                b_path = (backup_dir / m_entry["backup_file"]).resolve()
                if b_path.is_relative_to(backup_dir) and b_path.is_file():
                    shutil.copy2(b_path, t_path)
        raise BhRegeneratorError(f"Falha ao gravar .bh (rollback aplicado): {exc}", status_code=500) from exc

    invalidate_game_index_cache()

    detalhes = [
        {
            "rel_bh": it["rel_bh"],
            "acao": it["acao"],
            "entradas_finais": it["entradas_finais"],
            "conflitos_removidos": it["conflitos_removidos"],
            "corrompidas_removidas": it["corrompidas_removidas"],
            "duplicadas_removidas": it["duplicadas_removidas"],
        }
        for it in staged
    ]

    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, message, details_json)
        VALUES ('regeneracao_bh', 'project', ?, ?)
        """,
        (
            f"Regenerador de .bh: {totais['arquivos_alterados']} atualizado(s), "
            f"{totais['arquivos_criados']} criado(s), "
            f"{totais['conflitos_removidos']} conflito(s) removido(s).",
            json.dumps({"backup_id": backup_id, "resumo": totais}, ensure_ascii=False),
        ),
    )
    conn.commit()

    return {
        "ok": True,
        "alterado": True,
        "backup_id": backup_id,
        "resumo": totais,
        "detalhes": detalhes,
        "mensagem": (
            f"Regeneração concluída com backup ({backup_id}). "
            f"{totais['arquivos_alterados']} arquivo(s) atualizado(s), "
            f"{totais['arquivos_criados']} criado(s)."
        ),
    }


def list_bh_backups(backup_root: Path, project_id: str) -> list[dict[str, Any]]:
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
            if data.get("kind") != "bh_regen":
                continue
            out.append(
                {
                    "backup_id": entry.name,
                    "created_at": data.get("created_at", ""),
                    "total_arquivos": len(data.get("entries", [])),
                    "resumo": data.get("resumo", {}),
                }
            )
        except (OSError, json.JSONDecodeError):
            continue
    return out


def restore_bh_backup(
    conn: sqlite3.Connection,
    *,
    project_id: str,
    backup_root: Path,
    backup_id: str,
) -> dict[str, Any]:
    if not SAFE_PROJECT_ID_RE.match(project_id) or not SAFE_BACKUP_ID_RE.match(backup_id):
        raise BhRegeneratorError("Identificador de backup .bh inválido.")

    game_dir = find_game_dir(conn)
    if game_dir is None or not game_dir.is_dir():
        raise BhRegeneratorError("Pasta do FIFA 14 não encontrada neste computador.", status_code=404)
    resolved_game = game_dir.resolve()

    proj_root = (backup_root / project_id).resolve()
    bkp_dir = (proj_root / backup_id).resolve()
    if not bkp_dir.is_relative_to(proj_root) or not bkp_dir.is_dir():
        raise BhRegeneratorError("Backup .bh não encontrado.", status_code=404)

    mf = bkp_dir / "manifest.json"
    if not mf.is_file():
        raise BhRegeneratorError("Manifesto do backup .bh não encontrado.", status_code=404)
    try:
        data = json.loads(mf.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BhRegeneratorError("Manifesto do backup .bh corrompido.") from exc

    restored = 0
    removed_new = 0
    for entry in data.get("entries", []):
        rel_bh = str(entry.get("rel_bh") or "")
        if not rel_bh.lower().endswith(".bh"):
            continue
        target = (resolved_game / rel_bh).resolve()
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
            raise BhRegeneratorError(
                f"Integridade do backup falhou para '{rel_bh}'. Restauração cancelada."
            )
        tmp_path = target.with_suffix(target.suffix + ".tmp_restore")
        shutil.copy2(src, tmp_path)
        atomic_replace_file(tmp_path, target)
        restored += 1

    invalidate_game_index_cache()
    conn.execute(
        """
        INSERT INTO audit_log (action, entity_type, message, details_json)
        VALUES ('restauracao_bh', 'project', ?, ?)
        """,
        (
            f"Backup .bh '{backup_id}' restaurado ({restored} restaurado(s), {removed_new} removido(s)).",
            json.dumps({"backup_id": backup_id, "restaurados": restored, "removidos": removed_new}, ensure_ascii=False),
        ),
    )
    conn.commit()
    return {
        "ok": True,
        "backup_id": backup_id,
        "restaurados": restored,
        "removidos": removed_new,
    }
