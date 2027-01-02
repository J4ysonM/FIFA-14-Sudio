"""Extrator e decodificador puro-Python de assets reais do FIFA 14 (BIG/BH, DDS, RX3 -> PNG).

Lê exclusivamente em modo somente-leitura arquivos soltos em `Game/data/...` e arquivos
`.big` / `.bh` da instalação do FIFA 14 configurada em `project_meta.fifa_install_path`,
convertendo escudos, logos de ligas, minifaces e texturas de uniformes (`.rx3`/`.dds`)
para PNG com cache em disco por projeto.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import struct
import threading
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[3]
_DATA_DIR = os.environ.get("FIFA14_STUDIO_DATA_DIR")
PROJECTS_DIR = (Path(_DATA_DIR) / "projects") if _DATA_DIR else (PROJECT_ROOT / "projects")
SAFE_PROJECT_ID = re.compile(r"^[a-zA-Z0-9_-]+$")

KIT_TYPE_TO_NUM: dict[str, int] = {
    "home": 0,
    "away": 1,
    "gk": 2,
    "third": 3,
}

# Tabelas de expansão RGB565 -> 8-bit
_R5 = [(i << 3) | (i >> 2) for i in range(32)]
_G6 = [(i << 2) | (i >> 4) for i in range(64)]


@dataclass(frozen=True)
class AssetLocation:
    """Referência a um arquivo dentro da pasta do FIFA 14 ou de um `.big`."""

    virtual_path: str
    loose_path: Path | None = None
    big_path: Path | None = None
    offset: int = 0
    size: int = 0


@dataclass(frozen=True)
class BhHashEntry:
    big_path: Path
    offset: int
    size: int


_KNOWN_ASSET_MAGICS = (
    b"DDS ",
    b"RX3l",
    b"RX3b",
    b"\x89PNG\r\n\x1a\n",
    b"ChunkZip",
    b"chunkzip",
    b"ChunkRef",
    b"chunkref",
    b"CHNK",
    b"BIGF",
    b"BIG4",
)


def _is_zlib_header_bytes(b0: int, b1: int) -> bool:
    return (b0 & 0x0F) == 8 and (b0 >> 4) <= 7 and (((b0 << 8) | b1) % 31) == 0


def _looks_like_strong_asset_magic(head: bytes) -> bool:
    if len(head) < 4:
        return False
    if any(head.startswith(m) for m in _KNOWN_ASSET_MAGICS):
        return True
    if len(head) >= 6:
        if head[0] == 0x78 and _is_zlib_header_bytes(head[0], head[1]):
            return True
        for prefix_off in (4, 8, 12, 16):
            if len(head) >= prefix_off + 4 and any(
                head[prefix_off:].startswith(m) for m in _KNOWN_ASSET_MAGICS
            ):
                return True
            if (
                len(head) >= prefix_off + 2
                and head[prefix_off] == 0x78
                and _is_zlib_header_bytes(head[prefix_off], head[prefix_off + 1])
            ):
                return True
    return False


def _looks_like_ea_compressed_or_asset(head: bytes) -> bool:
    if len(head) < 4:
        return False
    if _looks_like_strong_asset_magic(head):
        return True
    if len(head) >= 6:
        if head[1] == 0xFB and (head[0] & 0x1E) == 0x10:
            return True
        for prefix_off in (4, 8, 12, 16):
            if len(head) >= prefix_off + 2:
                if head[prefix_off + 1] == 0xFB and (head[prefix_off] & 0x1E) == 0x10:
                    return True
    return False


class GameAssetIndex:
    """Índice em memória dos assets visuais de uma instalação do FIFA 14."""

    def __init__(self, game_dir: Path) -> None:
        self.game_dir = game_dir
        self.cache_key = str(game_dir.resolve())
        self.entries: dict[str, list[AssetLocation]] = {}
        self.by_basename: dict[str, list[str]] = {}
        self.bh_entries: dict[int, list[BhHashEntry]] = {}
        self.archive_stats: list[dict[str, Any]] = []
        self.loose_count: int = 0
        self._build()

    def _register(self, loc: AssetLocation) -> None:
        norm = loc.virtual_path
        bucket = self.entries.setdefault(norm, [])
        if loc not in bucket:
            if not bucket:
                base = norm.rsplit("/", 1)[-1]
                self.by_basename.setdefault(base, []).append(norm)
            bucket.append(loc)

    def _build(self) -> None:
        # 1. Arquivos soltos (mods / patches já extraídos têm prioridade máxima)
        loose_roots: list[tuple[Path, str]] = []
        for sub in ("ui", "sceneassets"):
            candidate = self.game_dir / "data" / sub
            if candidate.is_dir():
                loose_roots.append((candidate, f"data/{sub}"))
            direct_cand = self.game_dir / sub
            if direct_cand.is_dir() and direct_cand.resolve() != candidate.resolve():
                loose_roots.append((direct_cand, f"data/{sub}"))

        for extra_faces in (self.game_dir / "data" / "faces", self.game_dir / "faces"):
            if extra_faces.is_dir():
                loose_roots.append((extra_faces, "data/sceneassets/faces"))

        for extra_root_name in ("dlc", "patch"):
            extra_root = self.game_dir / extra_root_name
            if not extra_root.is_dir():
                continue
            try:
                for dirpath, dirnames, _filenames in os.walk(extra_root):
                    dp = Path(dirpath)
                    dirnames[:] = sorted(d for d in dirnames if not (dp / d).is_symlink())
                    if dp.name.lower() == "data" or dp == extra_root:
                        for sub in ("ui", "sceneassets"):
                            cand = dp / sub
                            if cand.is_dir():
                                loose_roots.append((cand, f"data/{sub}"))
                        faces_cand = dp / "faces"
                        if faces_cand.is_dir():
                            loose_roots.append((faces_cand, "data/sceneassets/faces"))
            except OSError:
                pass

        for root, prefix in loose_roots:
            try:
                for dirpath, _dirnames, filenames in os.walk(root):
                    dp = Path(dirpath)
                    rel_dir = dp.relative_to(root).as_posix()
                    base_prefix = prefix if rel_dir == "." else f"{prefix}/{rel_dir}"
                    for fn in filenames:
                        full = dp / fn
                        vpath = f"{base_prefix}/{fn}".lower().replace("\\", "/")
                        self._register(AssetLocation(virtual_path=vpath, loose_path=full))
                        self.loose_count += 1
            except OSError:
                continue

        # 2. Arquivos .big / .zdata e .bh (varredura completa em Game/, Game/data/**, Game/dlc/** e Game/patch/**)
        big_files: list[Path] = []
        try:
            candidates: list[Path] = []
            for p in self.game_dir.iterdir():
                if p.is_file() and p.suffix.lower() in (".big", ".zdata"):
                    candidates.append(p)
            for sub_name in ("data", "dlc", "patch"):
                sub_dir = self.game_dir / sub_name
                if not sub_dir.is_dir():
                    continue
                for dirpath, dirnames, filenames in os.walk(sub_dir, followlinks=False):
                    dp = Path(dirpath)
                    dirnames[:] = sorted(
                        d
                        for d in dirnames
                        if not (dp / d).is_symlink()
                        and not (sub_name == "data" and dp == sub_dir and d.lower() == "db")
                    )
                    for fn in filenames:
                        if fn.lower().endswith((".big", ".zdata")):
                            candidates.append(dp / fn)

            def _sort_key(p: Path) -> tuple[int, str]:
                s = str(p).lower()
                n = p.name.lower()
                if "patch" in s:
                    return (0, n)
                if "dlc" in s:
                    return (1, n)
                if n == "data3.big":
                    return (2, n)
                if "zdata" in n or n.endswith(".zdata"):
                    return (3, n)
                if n.startswith("data"):
                    return (4, n)
                return (5, n)

            seen_big: set[Path] = set()
            for bf in sorted(candidates, key=_sort_key):
                res = bf.resolve()
                if res not in seen_big and res.is_file():
                    seen_big.add(res)
                    big_files.append(res)
        except OSError:
            big_files = []

        for big_path in big_files:
            # Indexa primeiro o TOC (também descomprime arquivos .zdata/.big compactados se necessário)
            toc_count = self._index_big_archive(big_path)
            bh_path = _find_matching_bh(big_path, self.game_dir)
            bh_info: dict[str, Any] | None = None
            if bh_path is not None:
                bh_info = self._index_bh_archive(bh_path, big_path)
            try:
                rel_big = big_path.relative_to(self.game_dir.resolve()).as_posix()
            except ValueError:
                rel_big = big_path.name
            self.archive_stats.append(
                {
                    "big": rel_big,
                    "big_size": big_path.stat().st_size if big_path.is_file() else 0,
                    "toc_entries": toc_count,
                    "bh": bh_path.name if bh_path else None,
                    "bh_info": bh_info,
                }
            )

    def _index_big_archive(self, big_path: Path) -> int:
        try:
            file_size = big_path.stat().st_size
            if file_size < 16:
                return 0
            with big_path.open("rb") as f:
                header = f.read(32)
        except OSError:
            return 0

        magic = header[:4]
        arc_buf: bytes | None = None
        if magic not in (b"BIGF", b"BIG4"):
            if file_size <= 96 * 1024 * 1024 and (
                big_path.suffix.lower() == ".zdata"
                or _looks_like_ea_compressed_or_asset(header)
                or any(header[off : off + 4] in (b"BIGF", b"BIG4") for off in (4, 8, 12, 16))
            ):
                try:
                    raw_all = big_path.read_bytes()
                    dec = maybe_decompress(raw_all)
                    for off in (0, 4, 8, 12, 16):
                        if len(dec) >= off + 16 and dec[off : off + 4] in (b"BIGF", b"BIG4"):
                            arc_buf = dec[off:] if off > 0 else dec
                            break
                except OSError:
                    arc_buf = None
            if arc_buf is None:
                return 0
            with _INDEX_LOCK:
                _DECOMPRESSED_ARCHIVE_CACHE[big_path] = arc_buf
            file_size = len(arc_buf)
            header = arc_buf[:16]

        count_be, first_off_be = struct.unpack(">II", header[8:16])
        count_le, first_off_le = struct.unpack("<II", header[8:16])
        if 0 < count_be <= 500_000 and 16 <= first_off_be <= min(file_size, 64 * 1024 * 1024):
            count = count_be
            toc_limit = first_off_be
            endian = ">"
        elif 0 < count_le <= 500_000 and 16 <= first_off_le <= min(file_size, 64 * 1024 * 1024):
            count = count_le
            toc_limit = first_off_le
            endian = "<"
        else:
            return 0

        try:
            if arc_buf is not None:
                toc_bytes = arc_buf[16:toc_limit]
            else:
                with big_path.open("rb") as f:
                    f.seek(16)
                    toc_bytes = f.read(max(0, toc_limit - 16))
        except OSError:
            return 0

        pos = 0
        toc_len = len(toc_bytes)
        parsed = 0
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
            if entry_off + entry_size > file_size or entry_size <= 0:
                continue
            vpath = raw_name.strip().lstrip("/\\").lower().replace("\\", "/")
            if not vpath:
                continue
            if not vpath.startswith("data/"):
                if vpath.startswith(("ui/", "sceneassets/")):
                    vpath = f"data/{vpath}"
                elif vpath.startswith("faces/"):
                    vpath = f"data/sceneassets/{vpath}"
                elif vpath.startswith("2dheads/"):
                    vpath = f"data/ui/imgassets/heads/{vpath}"
                elif vpath.startswith(("heads/", "minifaces/", "playerheads/")):
                    vpath = f"data/ui/imgassets/{vpath}"
            self._register(
                AssetLocation(
                    virtual_path=vpath,
                    big_path=big_path,
                    offset=entry_off,
                    size=entry_size,
                )
            )
            parsed += 1
        return parsed

    def _index_bh_archive(self, bh_path: Path, big_path: Path) -> dict[str, Any] | None:
        try:
            data = bh_path.read_bytes()
            with _INDEX_LOCK:
                cached_buf = _DECOMPRESSED_ARCHIVE_CACHE.get(big_path)
            big_size = len(cached_buf) if cached_buf is not None else big_path.stat().st_size
        except OSError:
            return None
        if len(data) < 16 or big_size <= 0:
            return None

        parsed = _parse_bh_candidates(data)
        if not parsed:
            return None

        best_choice: tuple[tuple[int, int, int, int], int, int, str, int, int, bool] | None = None
        # Tenta todos os candidatos de cabeçalho válidos contra o arquivo .big real
        for start, count, endian, stride, exact in parsed:
            ext = _detect_bh_layout_ext(
                data,
                start,
                count,
                endian,
                big_path,
                big_size,
                stride=stride,
            )
            if ext is None:
                continue
            use_endian, off_is_v1, shift_bits, hash_idx, score = ext
            cand_rank = (score[0] + (5000 if exact else 0), score[1], score[2], 1 if stride == 12 else 0)
            if best_choice is None or cand_rank > best_choice[0]:
                best_choice = (cand_rank, start, count, use_endian, stride, shift_bits, off_is_v1)
                best_hash_idx = hash_idx

        if best_choice is None:
            return None

        _rank, start, count, use_endian, stride, shift_bits, off_is_v1 = best_choice
        hash_idx = best_hash_idx
        fmt = f"{use_endian}{'III' if stride == 12 else 'IIII'}"

        if stride == 16 and hash_idx != 0:
            sample_n = min(count, 64)
            step = max(1, count // max(1, sample_n))
            c2_vals: set[int] = set()
            c3_vals: set[int] = set()
            for i in range(0, count, step):
                off = start + i * stride
                if off + stride > len(data):
                    break
                v = struct.unpack_from(fmt, data, off)
                if v[2] > 0xFFFF:
                    c2_vals.add(v[2])
                if v[3] > 0xFFFF:
                    c3_vals.add(v[3])
            hash_idx = 3 if len(c3_vals) > len(c2_vals) else 2

        indexed = 0
        for i in range(count):
            off = start + i * stride
            if off + stride > len(data):
                break
            vals = struct.unpack_from(fmt, data, off)
            h, raw_off, raw_size = _unpack_bh_fields(vals, hash_idx, off_is_v1)
            real_off = raw_off << shift_bits
            if raw_size <= 0 or real_off < 16 or real_off + raw_size > big_size:
                if shift_bits and 16 <= raw_off and raw_off + raw_size <= big_size:
                    real_off = raw_off
                else:
                    continue
            self.bh_entries.setdefault(h, []).append(
                BhHashEntry(big_path=big_path, offset=real_off, size=raw_size)
            )
            indexed += 1

        return {
            "start": start,
            "count": count,
            "indexed": indexed,
            "endian": use_endian,
            "stride": stride,
            "shift_bits": shift_bits,
            "off_is_v1": off_is_v1,
            "hash_idx": hash_idx,
            "magic": data[:4].decode("latin1", errors="replace"),
        }

    def lookup_all(self, *candidate_paths: str) -> list[AssetLocation]:
        """Retorna todas as localizações possíveis (soltas, .bh e .big TOC) em ordem de prioridade."""
        results: list[AssetLocation] = []
        seen: set[AssetLocation] = set()

        def _add(loc: AssetLocation) -> None:
            if loc not in seen:
                seen.add(loc)
                results.append(loc)

        # 1. Arquivos soltos têm prioridade máxima sobre qualquer .big/.bh
        for p in candidate_paths:
            norm = p.strip().lstrip("/\\").lower().replace("\\", "/")
            for loc in self.entries.get(norm, ()):
                if loc.loose_path is not None:
                    _add(loc)

        # 2. Entradas .bh (FIFA 14 / Regenerator / Creation Master 14 usam .bh em runtime)
        if self.bh_entries:
            for p in candidate_paths:
                norm = p.strip().lstrip("/\\").lower().replace("\\", "/")
                for h in _candidate_ea_hashes(norm):
                    for bh in self.bh_entries.get(h, ()):
                        _add(
                            AssetLocation(
                                virtual_path=norm,
                                big_path=bh.big_path,
                                offset=bh.offset,
                                size=bh.size,
                            )
                        )

        # 3. TOC interno dos arquivos .big
        for p in candidate_paths:
            norm = p.strip().lstrip("/\\").lower().replace("\\", "/")
            for loc in self.entries.get(norm, ()):
                if loc.loose_path is None:
                    _add(loc)

        return results

    def lookup(self, *candidate_paths: str) -> AssetLocation | None:
        all_locs = self.lookup_all(*candidate_paths)
        return all_locs[0] if all_locs else None

    def lookup_basename_all(self, basename: str, must_contain: tuple[str, ...] = ()) -> list[AssetLocation]:
        key = basename.lower()
        paths = self.by_basename.get(key)
        if not paths:
            return []
        matched: list[AssetLocation] = []
        for p in paths:
            if not must_contain or any(part in p for part in must_contain):
                matched.extend(self.entries.get(p, ()))
        return matched

    def lookup_basename(self, basename: str, must_contain: tuple[str, ...] = ()) -> AssetLocation | None:
        all_locs = self.lookup_basename_all(basename, must_contain)
        return all_locs[0] if all_locs else None

    def lookup_prefix_all(self, prefix: str, suffix: str = ".rx3") -> list[AssetLocation]:
        norm_prefix = prefix.lower().replace("\\", "/")
        matches = [k for k in self.entries if k.startswith(norm_prefix) and k.endswith(suffix)]
        matches.sort()
        locs: list[AssetLocation] = []
        for k in matches:
            locs.extend(self.entries[k])
        return locs

    def lookup_prefix(self, prefix: str, suffix: str = ".rx3") -> AssetLocation | None:
        locs = self.lookup_prefix_all(prefix, suffix)
        return locs[0] if locs else None


def _find_matching_bh(big_path: Path, game_dir: Path | None = None) -> Path | None:
    for direct in (big_path.with_suffix(".bh"), Path(f"{big_path}.bh")):
        if direct.is_file():
            return direct
    target_stems = {big_path.stem.lower(), big_path.name.lower()}
    search_dirs = [big_path.parent]
    if game_dir is not None:
        for d in (game_dir, game_dir / "data"):
            if d.is_dir() and d not in search_dirs:
                search_dirs.append(d)
    for folder in search_dirs:
        try:
            for p in folder.iterdir():
                if p.is_file() and p.suffix.lower() == ".bh" and p.stem.lower() in target_stems:
                    return p
        except OSError:
            continue
    return None


def _parse_bh_candidates(data: bytes) -> list[tuple[int, int, str, int, bool]]:
    """Lista possíveis interpretações `(start, count, endian, stride, exact_len)` de um `.bh`."""
    n = len(data)
    cands: list[tuple[int, int, str, int, bool]] = []
    seen: set[tuple[int, int, str, int]] = set()

    def _add(start: int, count: int, endian: str, stride: int) -> None:
        if count <= 0 or count > 450_000 or start + count * stride > n:
            return
        key = (start, count, endian, stride)
        if key not in seen:
            seen.add(key)
            cands.append((start, count, endian, stride, start + count * stride == n))

    has_magic = n >= 16 and data[:4] in (b"BIG4", b"BIGF", b"BINF", b"BIGH")
    if has_magic:
        for start in (16, 12, 8):
            for count_off in (8, 4, 12):
                if count_off + 4 > start:
                    continue
                for endian in ("<", ">"):
                    cnt = struct.unpack_from(f"{endian}I", data, count_off)[0]
                    for stride in (12, 16):
                        _add(start, cnt, endian, stride)
        for stride in (12, 16):
            rem = n - 16
            if rem > 0 and rem % stride == 0:
                _add(16, rem // stride, "<", stride)
                _add(16, rem // stride, ">", stride)
    else:
        for start, count_offs in ((4, (0,)), (8, (0, 4)), (16, (8, 4, 0))):
            if n < start + 12:
                continue
            for count_off in count_offs:
                for endian in ("<", ">"):
                    cnt = struct.unpack_from(f"{endian}I", data, count_off)[0]
                    for stride in (12, 16):
                        _add(start, cnt, endian, stride)

    # Prioriza exact matches primeiro
    cands.sort(key=lambda c: (0 if c[4] else 1, 0 if c[3] == 12 else 1, c[0]))
    return cands


def _unpack_bh_fields(vals: tuple[int, ...], hash_idx: int, off_is_v1: bool) -> tuple[int, int, int]:
    if len(vals) == 3:
        if hash_idx == 0:
            h, v1, v2 = vals
        else:
            v1, v2, h = vals
    else:
        if hash_idx == 0:
            h, v1, v2, _extra = vals
        elif hash_idx == 2:
            v1, v2, h, _extra = vals
        else:
            v1, v2, _extra, h = vals
    return (h, v1, v2) if off_is_v1 else (h, v2, v1)


def _score_entry_magic(head: bytes) -> tuple[int, bool]:
    """Retorna `(peso_magic, is_strong)` para distinguir magic real de colisão aleatória."""
    if len(head) < 4:
        return (0, False)
    if any(head.startswith(m) for m in (b"DDS ", b"RX3l", b"RX3b", b"\x89PNG\r\n\x1a\n", b"ChunkZip", b"chunkzip", b"ChunkRef", b"chunkref", b"CHNK", b"BIGF", b"BIG4")):
        return (10, True)
    if head[0] == 0x78 and _is_zlib_header_bytes(head[0], head[1]):
        try:
            dec = zlib.decompressobj().decompress(head)
            if dec or head[1] in (0x01, 0x5E, 0x9C, 0xDA):
                return (8, True)
        except zlib.error:
            pass
    for prefix_off in (4, 8, 12, 16):
        if len(head) >= prefix_off + 4 and any(
            head[prefix_off:].startswith(m)
            for m in (b"DDS ", b"RX3l", b"RX3b", b"\x89PNG\r\n\x1a\n", b"ChunkZip", b"chunkzip", b"CHNK")
        ):
            return (8, True)
        if (
            len(head) >= prefix_off + 2
            and head[prefix_off] == 0x78
            and _is_zlib_header_bytes(head[prefix_off], head[prefix_off + 1])
        ):
            return (6, True)
        if len(head) >= prefix_off + 6 and head[prefix_off + 1] == 0xFB and (head[prefix_off] & 0x1E) == 0x10:
            sb = 4 if (head[prefix_off] & 0x80) else 3
            if prefix_off + 2 + sb <= len(head):
                usize = int.from_bytes(head[prefix_off + 2 : prefix_off + 2 + sb], "big")
                if 16 <= usize <= 32 * 1024 * 1024:
                    return (4, False)
    if len(head) >= 6 and head[1] == 0xFB and (head[0] & 0x1E) == 0x10:
        sb = 4 if (head[0] & 0x80) else 3
        if 2 + sb <= len(head):
            usize = int.from_bytes(head[2 : 2 + sb], "big")
            if 16 <= usize <= 32 * 1024 * 1024:
                return (4, False)
    return (0, False)


def _detect_bh_layout_ext(
    data: bytes,
    start: int,
    count: int,
    endian: str,
    big_path: Path,
    big_size: int,
    *,
    stride: int = 12,
) -> tuple[str, bool, int, int, tuple[int, int, int]] | None:
    """Detecta endianness, ordem (hash/offset/size) e shift << 4 retornando também o score."""
    if count <= 0 or start + stride > len(data):
        return None
    max_rows = min(count, (len(data) - start) // stride)
    if max_rows <= 0:
        return None
    sample_n = min(max_rows, 400)
    step = max(1, max_rows // sample_n)
    endians = (endian, ">" if endian == "<" else "<")
    rec_code = "III" if stride == 12 else "IIII"

    header_shift_hint: int | None = None
    if start >= 16 and data[:4] in (b"BINF", b"BIG4", b"BIGF"):
        val12 = struct.unpack_from(f"{endian}I", data, 12)[0]
        if val12 in (0, 4):
            header_shift_hint = val12

    best_score: tuple[int, int, int] = (-1, -1, -1)
    best_cfg: tuple[str, bool, int, int] | None = None

    with _INDEX_LOCK:
        cached_big_buf = _DECOMPRESSED_ARCHIVE_CACHE.get(big_path)
    f = None
    if cached_big_buf is None:
        try:
            f = big_path.open("rb")
        except OSError:
            f = None

    try:
        # Primeiro testa layout padrão (hash_idx=0); só testa hash_idx=2 (offset, size, hash) se nenhum forte aparecer
        for hash_idx in (0, 2):
            if hash_idx == 2 and best_score[0] >= 20_000:
                break
            for cand_endian in endians:
                rows = [
                    struct.unpack_from(f"{cand_endian}{rec_code}", data, start + i * stride)
                    for i in range(0, max_rows, step)
                ]
                for off_is_v1 in (True, False):
                    for shift_bits in (0, 4):
                        valid_count = 0
                        plausible_sizes = 0
                        max_off = 0
                        magic_weight = 0
                        strong_hits = 0
                        magic_checks = 0

                        for vals in rows:
                            _h, raw_off, raw_size = _unpack_bh_fields(vals, hash_idx, off_is_v1)
                            real_off = raw_off << shift_bits
                            if raw_size <= 0 or real_off < 16 or real_off + raw_size > big_size:
                                continue
                            valid_count += 1
                            if 16 <= raw_size <= 32 * 1024 * 1024:
                                plausible_sizes += 1
                            if real_off > max_off:
                                max_off = real_off
                            if (f is not None or cached_big_buf is not None) and magic_checks < 96 and raw_size >= 16:
                                magic_checks += 1
                                try:
                                    if cached_big_buf is not None:
                                        head = cached_big_buf[real_off : real_off + 32]
                                    else:
                                        assert f is not None
                                        f.seek(real_off)
                                        head = f.read(32)
                                    w, strong = _score_entry_magic(head)
                                    if w > 0:
                                        magic_weight += w
                                        if strong:
                                            strong_hits += 1
                                except OSError:
                                    pass

                        if valid_count == 0:
                            continue

                        reach_bonus = 1 if (shift_bits == 4 and max_off > big_size // 8) else 0
                        hint_bonus = 200 if (header_shift_hint is not None and shift_bits == header_shift_hint) else 0
                        prefer_raw = 1 if shift_bits == 0 else 0
                        hash_first_bonus = 50 if hash_idx == 0 else 0
                        endian_bonus = 15 if cand_endian == endian else 0
                        primary = (
                            strong_hits * 10000
                            + magic_weight * 500
                            + valid_count * 10
                            + plausible_sizes
                            + hint_bonus
                            + hash_first_bonus
                            + endian_bonus
                        )
                        score = (
                            primary,
                            valid_count,
                            prefer_raw if (strong_hits > 0 or magic_weight > 0) else reach_bonus,
                        )

                        if score > best_score:
                            best_score = score
                            best_cfg = (cand_endian, off_is_v1, shift_bits, hash_idx)
    finally:
        if f is not None:
            f.close()

    if best_cfg is None:
        return None
    return (*best_cfg, best_score)


def _detect_bh_layout(
    data: bytes,
    start: int,
    count: int,
    endian: str,
    big_path: Path,
    big_size: int,
) -> tuple[str, bool, int] | None:
    """Detecta automaticamente ordem dos campos (offset vs size), shift << 4 e endianness do .bh."""
    res = _detect_bh_layout_ext(data, start, count, endian, big_path, big_size, stride=12)
    if res is None:
        return None
    return res[0], res[1], res[2]


_INDEX_LOCK = threading.RLock()
_INDEX_CACHE: dict[str, GameAssetIndex] = {}
_MISS_CACHE: set[tuple[str, str]] = set()
_DECOMPRESSED_ARCHIVE_CACHE: dict[Path, bytes] = {}


def _ea_hash(path: str, seed: int = 0, use_xor: bool = False) -> int:
    h = seed & 0xFFFFFFFF
    if use_xor:
        for ch in path:
            h = ((h * 33) ^ ord(ch)) & 0xFFFFFFFF
    else:
        for ch in path:
            h = ((h * 33) + ord(ch)) & 0xFFFFFFFF
    return h


def _sdbm_hash(path: str, seed: int = 0) -> int:
    h = seed & 0xFFFFFFFF
    for ch in path:
        h = (ord(ch) + (h * 65599)) & 0xFFFFFFFF
    return h


def _fnv1a_hash(path: str) -> int:
    h = 0x811C9DC5
    for ch in path:
        h = ((h ^ ord(ch)) * 0x01000193) & 0xFFFFFFFF
    return h


def _ea_mixed_case_variant(norm_path: str) -> str:
    replacements = (
        ("imgassets/", "imgAssets/"),
        ("/2dheads/", "/2dHeads/"),
        ("sceneassets/", "sceneAssets/"),
        ("/leaguelogos/", "/LeagueLogos/"),
        ("/leaguebanners/", "/LeagueBanners/"),
        ("/matchbanner/", "/MatchBanner/"),
        ("/compobj/", "/CompObj/"),
        ("/playerheads/", "/PlayerHeads/"),
        ("/minifaces/", "/MiniFaces/"),
    )
    out = norm_path
    for src, dst in replacements:
        out = out.replace(src, dst)
    return out


def _candidate_ea_hashes(norm_path: str) -> tuple[int, ...]:
    base_variants = [norm_path]
    if norm_path.startswith("data/"):
        base_variants.append(norm_path[5:])

    variants: list[str] = []
    for base in base_variants:
        variants.append(base)
        variants.append(base.replace("/", "\\"))
        mixed = _ea_mixed_case_variant(base)
        if mixed != base:
            variants.append(mixed)
            variants.append(mixed.replace("/", "\\"))
        if "/faces/" in base or "/heads/" in base:
            cap = mixed.replace("/faces/", "/Faces/").replace("/heads/", "/Heads/")
            if cap != mixed:
                variants.append(cap)
                variants.append(cap.replace("/", "\\"))

    hashes: list[int] = []
    for vp in dict.fromkeys(variants):
        for seed in (5381, 0):
            hashes.append(_ea_hash(vp, seed, False))
            hashes.append(_ea_hash(vp, seed, True))
        hashes.append(_sdbm_hash(vp, 0))
        hashes.append(_fnv1a_hash(vp))
    return tuple(dict.fromkeys(hashes))


def find_game_dir(conn: sqlite3.Connection) -> Path | None:
    """Localiza a pasta `Game/` do FIFA 14 a partir dos metadados do projeto."""
    try:
        meta = conn.execute(
            "SELECT fifa_install_path, source_db_path FROM project_meta WHERE id = 1"
        ).fetchone()
    except sqlite3.Error:
        return None
    if meta is None:
        return None

    roots: list[Path] = []
    for raw in (meta["fifa_install_path"], meta["source_db_path"]):
        if not raw:
            continue
        p = Path(str(raw)).expanduser()
        cand = p if p.is_dir() else p.parent
        for _ in range(5):
            if cand not in roots:
                roots.append(cand)
            if cand.parent == cand:
                break
            cand = cand.parent

    def _has_direct_big_or_bh(folder: Path) -> bool:
        try:
            return any(
                p.is_file() and p.suffix.lower() in (".big", ".bh", ".zdata")
                for p in folder.iterdir()
            )
        except OSError:
            return False

    def _looks_like_game_root(d: Path) -> bool:
        if not d.is_dir() or d.parent == d:
            return False
        if _has_direct_big_or_bh(d):
            return True
        data_sub = d / "data"
        if data_sub.is_dir():
            if (
                (data_sub / "ui").is_dir()
                or (data_sub / "sceneassets").is_dir()
                or (data_sub / "faces").is_dir()
                or (data_sub / "db").is_dir()
                or (data_sub / "loc").is_dir()
                or _has_direct_big_or_bh(data_sub)
            ):
                return True
            try:
                for sub in data_sub.iterdir():
                    if sub.is_dir() and _has_direct_big_or_bh(sub):
                        return True
            except OSError:
                pass
        if (d / "dlc").is_dir() or (d / "fifasetup").is_dir() or (d / "fifa14.exe").is_file():
            return True
        return False

    for cand in roots:
        if not cand.is_dir():
            continue
        # Se `cand` for a subpasta `data/`, prioriza o diretório pai (`Game/`) caso ele seja a raiz real do jogo
        if cand.name.lower() == "data" and _looks_like_game_root(cand.parent):
            return cand.parent
        if _looks_like_game_root(cand):
            return cand
        if _has_direct_big_or_bh(cand):
            if cand.name.lower() == "data" and _looks_like_game_root(cand.parent):
                return cand.parent
            return cand
    return None


def get_game_index(conn: sqlite3.Connection) -> GameAssetIndex | None:
    game_dir = find_game_dir(conn)
    if game_dir is None:
        return None
    key = str(game_dir.resolve())
    with _INDEX_LOCK:
        idx = _INDEX_CACHE.get(key)
        if idx is None:
            idx = GameAssetIndex(game_dir)
            _INDEX_CACHE[key] = idx
        return idx


def invalidate_game_index_cache() -> None:
    with _INDEX_LOCK:
        _INDEX_CACHE.clear()
        _MISS_CACHE.clear()
        _DECOMPRESSED_ARCHIVE_CACHE.clear()


def invalidate_player_miniface_cache(project_id: str | None, playerid: int) -> None:
    """Limpa o cache em memória e em disco da miniface de um jogador específico."""
    cache_key = f"face_{playerid}"
    with _INDEX_LOCK:
        for k in [key for key in _MISS_CACHE if key[1] == cache_key]:
            _MISS_CACHE.discard(k)
    if project_id and SAFE_PROJECT_ID.match(project_id):
        cdir = _cache_dir(project_id)
        for p in cdir.glob(f"{cache_key}*"):
            if p.is_file() and p.resolve().is_relative_to(cdir):
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass


# ---------------------------------------------------------------------------
# Descompressão (RefPack 0x10FB / zlib / ChunkZip / ChunkRef)
# ---------------------------------------------------------------------------


def _refpack_uncompressed_size(data: bytes) -> tuple[int, int] | None:
    if len(data) < 6:
        return None
    b0, b1 = data[0], data[1]
    if b1 != 0xFB or (b0 & 0x1E) != 0x10:
        return None
    pos = 2
    size_bytes = 4 if (b0 & 0x80) else 3
    if b0 & 0x01:
        pos += size_bytes
    if pos + size_bytes > len(data):
        return None
    usize = int.from_bytes(data[pos : pos + size_bytes], "big")
    if usize <= 0 or usize > 128 * 1024 * 1024:
        return None
    return usize, pos + size_bytes


def _decompress_refpack_with_consumed(data: bytes) -> tuple[bytes, int]:
    parsed = _refpack_uncompressed_size(data)
    if parsed is None:
        return data, 0
    uncompressed_size, pos = parsed

    out = bytearray()
    n = len(data)
    while pos < n and len(out) < uncompressed_size:
        c0 = data[pos]
        pos += 1
        if c0 < 0x80:
            if pos >= n:
                break
            c1 = data[pos]
            pos += 1
            lit_len = c0 & 0x03
            copy_len = ((c0 & 0x1C) >> 2) + 3
            dist = ((c0 & 0x60) << 3) + c1 + 1
        elif c0 < 0xC0:
            if pos + 1 >= n:
                break
            c1, c2 = data[pos], data[pos + 1]
            pos += 2
            lit_len = (c1 >> 6) & 0x03
            copy_len = (c0 & 0x3F) + 4
            dist = ((c1 & 0x3F) << 8) + c2 + 1
        elif c0 < 0xE0:
            if pos + 2 >= n:
                break
            c1, c2, c3 = data[pos], data[pos + 1], data[pos + 2]
            pos += 3
            lit_len = c0 & 0x03
            copy_len = ((c0 & 0x0C) << 6) + c3 + 5
            dist = ((c0 & 0x10) << 12) + (c1 << 8) + c2 + 1
        elif c0 <= 0xFB:
            lit_len = ((c0 & 0x1F) + 1) * 4
            copy_len = 0
            dist = 0
        else:
            lit_len = c0 & 0x03
            if lit_len:
                out.extend(data[pos : pos + lit_len])
                pos += min(lit_len, n - pos)
            break

        if lit_len:
            out.extend(data[pos : pos + lit_len])
            pos += lit_len

        if copy_len > 0 and dist > 0:
            start = len(out) - dist
            if start < 0:
                break
            for _ in range(copy_len):
                out.append(out[start])
                start += 1

    return bytes(out), pos


def decompress_refpack(data: bytes) -> bytes:
    """Descomprime fluxo EA RefPack (QFS, magic `0x10FB` / `0x90FB`)."""
    out, consumed = _decompress_refpack_with_consumed(data)
    return out if consumed > 0 else data


def _decompress_zlib_chunks(data: bytes) -> bytes | None:
    out = bytearray()
    pos = 0
    n = len(data)
    while pos < n - 2:
        if data[pos] == 0x78 and _is_zlib_header_bytes(data[pos], data[pos + 1]):
            try:
                d = zlib.decompressobj()
                chunk = d.decompress(data[pos:])
                if chunk:
                    out.extend(chunk)
                    consumed = len(data[pos:]) - len(d.unused_data)
                    pos += max(2, consumed)
                    continue
            except zlib.error:
                pass
        nxt = -1
        for magic in (b"\x78\x9c", b"\x78\x5e", b"\x78\xda", b"\x78\x01"):
            found = data.find(magic, pos + 1)
            if found >= 0 and (nxt < 0 or found < nxt):
                nxt = found
        if nxt < 0:
            break
        pos = nxt
    return bytes(out) if out else None


def _decompress_refpack_chunks(data: bytes, start_pos: int = 8) -> bytes | None:
    out = bytearray()
    pos = max(0, start_pos)
    n = len(data)
    chunks_found = 0
    while pos < n - 6:
        parsed = _refpack_uncompressed_size(data[pos:])
        if parsed is not None:
            chunk, consumed = _decompress_refpack_with_consumed(data[pos:])
            if consumed > 0 and len(chunk) >= 4:
                out.extend(chunk)
                chunks_found += 1
                pos += max(6, consumed)
                continue
        nxt = data.find(b"\xfb", pos + 2)
        if nxt < 0:
            break
        pos = nxt - 1
    if chunks_found == 0 or not out:
        return None
    return bytes(out)


def _maybe_decompress_once(data: bytes) -> bytes:
    if len(data) < 6:
        return data
    if any(data.startswith(m) for m in (b"DDS ", b"RX3l", b"RX3b", b"\x89PNG\r\n\x1a\n")):
        return data

    if data[1] == 0xFB and (data[0] & 0x1E) == 0x10:
        dec = decompress_refpack(data)
        if dec != data and len(dec) >= 12:
            return dec

    if data[0] == 0x78 and _is_zlib_header_bytes(data[0], data[1]):
        try:
            return zlib.decompress(data)
        except zlib.error:
            pass

    hdr8 = data[:8].lower()
    if hdr8.startswith((b"chunkzip", b"chunkref")) or data[:4] == b"CHNK":
        z_out = _decompress_zlib_chunks(data)
        if z_out:
            return z_out
        r_out = _decompress_refpack_chunks(data, 8)
        if r_out:
            return r_out

    # Cabeçalho EA de tamanho/metadados (4, 8, 12 ou 16 bytes) antes de RefPack, zlib ou ChunkZip
    for prefix_off in (4, 8, 12, 16):
        if len(data) <= prefix_off + 6:
            break
        sub = data[prefix_off:]
        if any(sub.startswith(m) for m in (b"DDS ", b"RX3l", b"RX3b", b"\x89PNG\r\n\x1a\n")):
            return sub
        if sub[1] == 0xFB and (sub[0] & 0x1E) == 0x10:
            dec = decompress_refpack(sub)
            if len(dec) >= 16 and dec != sub:
                return dec
        if sub[0] == 0x78 and _is_zlib_header_bytes(sub[0], sub[1]):
            try:
                return zlib.decompress(sub)
            except zlib.error:
                pass
        sub8 = sub[:8].lower()
        if sub8.startswith((b"chunkzip", b"chunkref")) or sub[:4] == b"CHNK":
            z_out = _decompress_zlib_chunks(sub)
            if z_out:
                return z_out
            r_out = _decompress_refpack_chunks(sub, 8)
            if r_out:
                return r_out
    return data


def maybe_decompress(data: bytes) -> bytes:
    cur = data
    for _ in range(3):
        nxt = _maybe_decompress_once(cur)
        if nxt == cur:
            break
        cur = nxt
        if any(cur.startswith(m) for m in (b"DDS ", b"RX3l", b"RX3b", b"\x89PNG\r\n\x1a\n")):
            break
    return cur


def _read_raw_location_bytes(loc: AssetLocation) -> bytes | None:
    try:
        if loc.loose_path is not None:
            return loc.loose_path.read_bytes()
        if loc.big_path is not None and loc.size > 0:
            with _INDEX_LOCK:
                cached = _DECOMPRESSED_ARCHIVE_CACHE.get(loc.big_path)
            if cached is not None:
                return cached[loc.offset : loc.offset + loc.size]
            with loc.big_path.open("rb") as f:
                f.seek(loc.offset)
                return f.read(loc.size)
        return None
    except OSError:
        return None


def _read_location_bytes(loc: AssetLocation) -> bytes | None:
    raw = _read_raw_location_bytes(loc)
    if raw is None:
        return None
    return maybe_decompress(raw)


# ---------------------------------------------------------------------------
# Decodificador DXT1 / DXT3 / DXT5 / BGRA8888 / 16-bit -> PNG puro-Python
# ---------------------------------------------------------------------------


def _decode_dxt_blocks(raw: bytes, width: int, height: int, mode: str) -> bytes:
    """Decodifica DXT1, DXT3 ou DXT5 para RGBA (width * height * 4)."""
    bw = max(1, (width + 3) // 4)
    bh = max(1, (height + 3) // 4)
    block_size = 8 if mode == "DXT1" else 16
    needed = bw * bh * block_size
    if len(raw) < needed:
        raw = raw.ljust(needed, b"\x00")

    out = bytearray(width * height * 4)
    stride = width * 4
    r5 = _R5
    g6 = _G6
    pos = 0

    for by in range(bh):
        py_base = by * 4
        for bx in range(bw):
            px_base = bx * 4
            if mode == "DXT1":
                c0, c1, cbits = struct.unpack_from("<HHI", raw, pos)
                pos += 8
                alphas = None
            elif mode == "DXT3":
                alpha64 = int.from_bytes(raw[pos : pos + 8], "little")
                c0, c1, cbits = struct.unpack_from("<HHI", raw, pos + 8)
                pos += 16
                alphas = [(((alpha64 >> (4 * i)) & 0xF) * 17) for i in range(16)]
            else:  # DXT5
                a0 = raw[pos]
                a1 = raw[pos + 1]
                abits = int.from_bytes(raw[pos + 2 : pos + 8], "little")
                c0, c1, cbits = struct.unpack_from("<HHI", raw, pos + 8)
                pos += 16
                if a0 > a1:
                    pal = (
                        a0,
                        a1,
                        (6 * a0 + a1) // 7,
                        (5 * a0 + 2 * a1) // 7,
                        (4 * a0 + 3 * a1) // 7,
                        (3 * a0 + 4 * a1) // 7,
                        (2 * a0 + 5 * a1) // 7,
                        (a0 + 6 * a1) // 7,
                    )
                else:
                    pal = (
                        a0,
                        a1,
                        (4 * a0 + a1) // 5,
                        (3 * a0 + 2 * a1) // 5,
                        (2 * a0 + 3 * a1) // 5,
                        (a0 + 4 * a1) // 5,
                        0,
                        255,
                    )
                alphas = [pal[(abits >> (3 * i)) & 7] for i in range(16)]

            r0 = r5[(c0 >> 11) & 0x1F]
            g0 = g6[(c0 >> 5) & 0x3F]
            b0 = r5[c0 & 0x1F]
            r1 = r5[(c1 >> 11) & 0x1F]
            g1 = g6[(c1 >> 5) & 0x3F]
            b1 = r5[c1 & 0x1F]

            if mode == "DXT1" and c0 <= c1:
                colors = (
                    (r0, g0, b0, 255),
                    (r1, g1, b1, 255),
                    ((r0 + r1) >> 1, (g0 + g1) >> 1, (b0 + b1) >> 1, 255),
                    (0, 0, 0, 0),
                )
            else:
                colors = (
                    (r0, g0, b0, 255),
                    (r1, g1, b1, 255),
                    ((2 * r0 + r1) // 3, (2 * g0 + g1) // 3, (2 * b0 + b1) // 3, 255),
                    ((r0 + 2 * r1) // 3, (g0 + 2 * g1) // 3, (b0 + 2 * b1) // 3, 255),
                )

            for ty in range(4):
                py = py_base + ty
                if py >= height:
                    break
                row_off = py * stride
                idx_base = ty * 4
                for tx in range(4):
                    px = px_base + tx
                    if px >= width:
                        break
                    pidx = idx_base + tx
                    r, g, b, a = colors[(cbits >> (2 * pidx)) & 3]
                    if alphas is not None:
                        a = alphas[pidx]
                    dst = row_off + px * 4
                    out[dst] = r
                    out[dst + 1] = g
                    out[dst + 2] = b
                    out[dst + 3] = a

    return bytes(out)


def _decode_raw_pixels(raw: bytes, width: int, height: int, fmt: str) -> bytes:
    total = width * height
    out = bytearray(total * 4)
    if fmt in ("BGRA8888", "BGRX8888"):
        need = total * 4
        buf = raw[:need].ljust(need, b"\x00")
        opaque = fmt == "BGRX8888"
        for i in range(0, need, 4):
            out[i] = buf[i + 2]
            out[i + 1] = buf[i + 1]
            out[i + 2] = buf[i]
            out[i + 3] = 255 if opaque else buf[i + 3]
    elif fmt == "RGBA8888":
        need = total * 4
        return raw[:need].ljust(need, b"\xff")
    elif fmt == "BGR888":
        need = total * 3
        buf = raw[:need].ljust(need, b"\x00")
        j = 0
        for i in range(0, need, 3):
            out[j] = buf[i + 2]
            out[j + 1] = buf[i + 1]
            out[j + 2] = buf[i]
            out[j + 3] = 255
            j += 4
    elif fmt == "RGB888":
        need = total * 3
        buf = raw[:need].ljust(need, b"\x00")
        j = 0
        for i in range(0, need, 3):
            out[j] = buf[i]
            out[j + 1] = buf[i + 1]
            out[j + 2] = buf[i + 2]
            out[j + 3] = 255
            j += 4
    elif fmt == "R5G6B5":
        need = total * 2
        buf = raw[:need].ljust(need, b"\x00")
        j = 0
        r5, g6 = _R5, _G6
        for i in range(0, need, 2):
            v = buf[i] | (buf[i + 1] << 8)
            out[j] = r5[(v >> 11) & 0x1F]
            out[j + 1] = g6[(v >> 5) & 0x3F]
            out[j + 2] = r5[v & 0x1F]
            out[j + 3] = 255
            j += 4
    elif fmt == "A4R4G4B4":
        need = total * 2
        buf = raw[:need].ljust(need, b"\x00")
        j = 0
        for i in range(0, need, 2):
            v = buf[i] | (buf[i + 1] << 8)
            out[j] = ((v >> 8) & 0xF) * 17
            out[j + 1] = ((v >> 4) & 0xF) * 17
            out[j + 2] = (v & 0xF) * 17
            out[j + 3] = ((v >> 12) & 0xF) * 17
            j += 4
    elif fmt == "A1R5G5B5":
        need = total * 2
        buf = raw[:need].ljust(need, b"\x00")
        j = 0
        r5 = _R5
        for i in range(0, need, 2):
            v = buf[i] | (buf[i + 1] << 8)
            out[j] = r5[(v >> 10) & 0x1F]
            out[j + 1] = r5[(v >> 5) & 0x1F]
            out[j + 2] = r5[v & 0x1F]
            out[j + 3] = 255 if (v & 0x8000) else 0
            j += 4
    elif fmt == "L8":
        buf = raw[:total].ljust(total, b"\x00")
        j = 0
        for b in buf:
            out[j] = b
            out[j + 1] = b
            out[j + 2] = b
            out[j + 3] = 255
            j += 4
    elif fmt == "A8":
        buf = raw[:total].ljust(total, b"\x00")
        j = 0
        for b in buf:
            out[j] = 255
            out[j + 1] = 255
            out[j + 2] = 255
            out[j + 3] = b
            j += 4
    elif fmt == "A8L8":
        need = total * 2
        buf = raw[:need].ljust(need, b"\x00")
        j = 0
        for i in range(0, need, 2):
            lum, alp = buf[i], buf[i + 1]
            out[j] = lum
            out[j + 1] = lum
            out[j + 2] = lum
            out[j + 3] = alp
            j += 4
    return bytes(out)


def _decode_bitmask_pixels(
    raw: bytes,
    width: int,
    height: int,
    bpp: int,
    r_mask: int,
    g_mask: int,
    b_mask: int,
    a_mask: int,
    luminance_only: bool = False,
) -> bytes:
    total = width * height
    byte_step = bpp // 8
    need = total * byte_step
    buf = raw[:need].ljust(need, b"\x00")
    out = bytearray(total * 4)

    def _chan(mask: int) -> tuple[int, int, int]:
        if mask == 0:
            return (0, 0, 0)
        shift = (mask & -mask).bit_length() - 1
        bits = (mask >> shift).bit_count()
        maxv = (1 << bits) - 1
        return (mask, shift, maxv)

    rm, rs, rmax = _chan(r_mask)
    gm, gs, gmax = _chan(g_mask)
    bm, bs, bmax = _chan(b_mask)
    am, as_, amax = _chan(a_mask)

    j = 0
    for i in range(0, need, byte_step):
        if byte_step == 4:
            val = int.from_bytes(buf[i : i + 4], "little")
        elif byte_step == 3:
            val = buf[i] | (buf[i + 1] << 8) | (buf[i + 2] << 16)
        elif byte_step == 2:
            val = buf[i] | (buf[i + 1] << 8)
        else:
            val = buf[i]

        r = (((val & rm) >> rs) * 255 // rmax) if rmax else 0
        if luminance_only and gmax == 0 and bmax == 0:
            g = r
            b = r
        else:
            g = (((val & gm) >> gs) * 255 // gmax) if gmax else 0
            b = (((val & bm) >> bs) * 255 // bmax) if bmax else 0
        a = (((val & am) >> as_) * 255 // amax) if amax else 255

        out[j] = r
        out[j + 1] = g
        out[j + 2] = b
        out[j + 3] = a
        j += 4
    return bytes(out)


def rgba_to_png(width: int, height: int, rgba: bytes) -> bytes:
    """Codifica buffer RGBA em PNG sem dependências externas."""
    stride = width * 4
    raw_lines = bytearray((stride + 1) * height)
    for y in range(height):
        src = y * stride
        dst = y * (stride + 1)
        raw_lines[dst] = 0
        raw_lines[dst + 1 : dst + 1 + stride] = rgba[src : src + stride]

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw_lines), level=4)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def decode_dds_to_rgba(data: bytes) -> tuple[int, int, bytes] | None:
    if len(data) < 128 or data[:4] != b"DDS ":
        return None
    height = struct.unpack_from("<I", data, 12)[0]
    width = struct.unpack_from("<I", data, 16)[0]
    if width <= 0 or height <= 0 or width > 4096 or height > 4096:
        return None

    pf_flags = struct.unpack_from("<I", data, 80)[0]
    fourcc = data[84:88]
    rgb_bits = struct.unpack_from("<I", data, 88)[0]
    r_mask, g_mask, b_mask, a_mask = struct.unpack_from("<4I", data, 92)
    payload_offset = 128

    mode: str | None = None
    if pf_flags & 0x4:  # DDPF_FOURCC
        if fourcc == b"DXT1":
            mode = "DXT1"
        elif fourcc == b"DXT3":
            mode = "DXT3"
        elif fourcc == b"DXT5":
            mode = "DXT5"
        elif fourcc == b"DX10" and len(data) >= 148:
            dxgi = struct.unpack_from("<I", data, 128)[0]
            payload_offset = 148
            if dxgi in (70, 71, 72):
                mode = "DXT1"
            elif dxgi in (73, 74, 75):
                mode = "DXT3"
            elif dxgi in (76, 77, 78):
                mode = "DXT5"
            elif dxgi in (27, 28, 29, 30, 31, 32):
                mode = "RGBA8888"
            elif dxgi in (87, 90, 91):
                mode = "BGRA8888"
            elif dxgi in (88, 93):
                mode = "BGRX8888"
            elif dxgi == 61:
                mode = "L8"
            elif dxgi == 65:
                mode = "A8"
        else:
            d3dfmt = struct.unpack("<I", fourcc)[0]
            d3d_map = {
                20: "BGR888",
                21: "BGRA8888",
                22: "BGRX8888",
                23: "R5G6B5",
                24: "A1R5G5B5",
                25: "A1R5G5B5",
                26: "A4R4G4B4",
                28: "A8",
                50: "L8",
                51: "A8L8",
            }
            mode = d3d_map.get(d3dfmt)

    if mode is None and rgb_bits in (32, 24, 16, 8):
        if rgb_bits == 32:
            if r_mask == 0x000000FF and g_mask == 0x0000FF00 and b_mask == 0x00FF0000:
                mode = "RGBA8888"
            elif r_mask == 0x00FF0000 and g_mask == 0x0000FF00 and b_mask == 0x000000FF:
                mode = "BGRX8888" if a_mask == 0 else "BGRA8888"
            elif r_mask or g_mask or b_mask:
                mode = "BITMASK"
            else:
                mode = "BGRA8888"
        elif rgb_bits == 24:
            mode = "RGB888" if r_mask == 0x0000FF else "BGR888"
        elif rgb_bits == 16:
            if r_mask == 0xF800 and g_mask == 0x07E0 and b_mask == 0x001F:
                mode = "R5G6B5"
            elif r_mask == 0x0F00 and g_mask == 0x00F0 and b_mask == 0x000F and a_mask == 0xF000:
                mode = "A4R4G4B4"
            elif r_mask == 0x7C00 and g_mask == 0x03E0 and b_mask == 0x001F:
                mode = "A1R5G5B5"
            elif (pf_flags & 0x20000) and r_mask == 0x00FF and a_mask == 0xFF00:
                mode = "A8L8"
            elif r_mask or g_mask or b_mask or a_mask:
                mode = "BITMASK"
        elif rgb_bits == 8:
            if (pf_flags & 0x2) and r_mask == 0 and a_mask == 0xFF:
                mode = "A8"
            else:
                mode = "L8"

    if mode is None:
        return None

    pixels = data[payload_offset:]
    if mode in ("DXT1", "DXT3", "DXT5"):
        rgba = _decode_dxt_blocks(pixels, width, height, mode)
    elif mode == "BITMASK":
        rgba = _decode_bitmask_pixels(
            pixels,
            width,
            height,
            rgb_bits,
            r_mask,
            g_mask,
            b_mask,
            a_mask,
            luminance_only=bool(pf_flags & 0x20000),
        )
    else:
        rgba = _decode_raw_pixels(pixels, width, height, mode)
        if rgb_bits == 32 and a_mask == 0 and not (pf_flags & 0x1):
            ba = bytearray(rgba)
            for i in range(3, len(ba), 4):
                ba[i] = 255
            rgba = bytes(ba)
    return width, height, rgba


def _expected_tex_bytes(width: int, height: int, fmt: str) -> int:
    if fmt == "DXT1":
        return max(1, (width + 3) // 4) * max(1, (height + 3) // 4) * 8
    if fmt in ("DXT3", "DXT5"):
        return max(1, (width + 3) // 4) * max(1, (height + 3) // 4) * 16
    if fmt in ("BGRA8888", "RGBA8888", "BGRX8888"):
        return width * height * 4
    if fmt in ("BGR888", "RGB888"):
        return width * height * 3
    if fmt in ("R5G6B5", "A4R4G4B4", "A1R5G5B5", "A8L8"):
        return width * height * 2
    if fmt in ("L8", "A8"):
        return width * height
    return 0


def _decode_rx3_texture_section(section: bytes, endian: str) -> tuple[int, int, bytes] | None:
    """Decodifica uma seção de textura (`0x7A0B60DA` etc.) dentro de um arquivo RX3."""
    if not section:
        return None
    if section[:2] == b"\x10\xfb" or (len(section) >= 2 and section[0] == 0x78 and _is_zlib_header_bytes(section[0], section[1])):
        section = maybe_decompress(section)
    if section.startswith(b"DDS "):
        return decode_dds_to_rgba(section)
    if len(section) < 24:
        return None

    fmt_map = {
        0: "DXT1",
        1: "DXT3",
        2: "DXT5",
        3: "BGRA8888",
        4: "RGBA8888",
        5: "L8",
        6: "A8L8",
        7: "BGRA8888",
        8: "RGB888",
        9: "BGR888",
        10: "DXT1",
        11: "DXT5",
        12: "BGRA8888",
        13: "BGRX8888",
        14: "A4R4G4B4",
        0x14: "R5G6B5",
        0x15: "BGRA8888",
        0x16: "BGRA8888",
        0x17: "BGRX8888",
        0x18: "RGBA8888",
        0x19: "A4R4G4B4",
        0x1A: "A1R5G5B5",
    }

    candidates: list[tuple[int, int, str, int]] = []

    for fmt_pos in (4, 7):
        fmt_b = section[fmt_pos]
        w_a, h_a, _d_a = struct.unpack_from(f"{endian}HHH", section, 8)
        if fmt_b in fmt_map and 4 <= w_a <= 4096 and 4 <= h_a <= 4096:
            for raw_mips in (section[14], section[13], section[15], section[12]):
                m = 1 if raw_mips == 0 else raw_mips
                if 1 <= m <= 14:
                    candidates.append((w_a, h_a, fmt_map[fmt_b], m))

    for fmt_pos in (0, 3):
        fmt_c = section[fmt_pos]
        w_b, h_b = struct.unpack_from(f"{endian}HH", section, 4)
        for raw_mips_b in (section[10], section[11]):
            m_b = 1 if raw_mips_b == 0 else raw_mips_b
            if fmt_c in fmt_map and 4 <= w_b <= 4096 and 4 <= h_b <= 4096 and 1 <= m_b <= 14:
                candidates.append((w_b, h_b, fmt_map[fmt_c], m_b))

    sec_len = len(section)
    for width, height, fmt, mips in dict.fromkeys(candidates):
        mip0_size = _expected_tex_bytes(width, height, fmt)
        if mip0_size <= 0 or mip0_size > sec_len:
            continue

        total_mips = 0
        total_mips_aligned16 = 0
        mw, mh = width, height
        for _ in range(mips):
            sz = _expected_tex_bytes(mw, mh, fmt)
            total_mips += sz
            total_mips_aligned16 += (sz + 15) & ~15
            mw = max(1, mw // 2)
            mh = max(1, mh // 2)

        # Verifica tabela de mipmaps padrão em section[16 : 16 + mips*8] ou header_len=32
        mip_table_offsets: list[int] = []
        table_mip_sum = 0
        if 16 + mips * 8 <= sec_len:
            try:
                tbl_sizes = [
                    struct.unpack_from(f"{endian}II", section, 16 + i * 8)[1]
                    for i in range(mips)
                ]
                if tbl_sizes and tbl_sizes[0] >= mip0_size and sum(tbl_sizes) <= sec_len:
                    table_mip_sum = sum(tbl_sizes)
            except struct.error:
                table_mip_sum = 0

        for header_len in (16, 32):
            off_tbl = header_len + mips * 8
            off_tbl_16 = (off_tbl + 15) & ~15
            off_tbl_wide = header_len + mips * 16
            off_tbl_wide_16 = (off_tbl_wide + 15) & ~15
            mip_table_offsets.extend([off_tbl, off_tbl_16, off_tbl_wide, off_tbl_wide_16])

        offsets_to_try = [
            *mip_table_offsets,
            sec_len - total_mips,
            sec_len - total_mips_aligned16,
            sec_len - mip0_size,
        ]
        if table_mip_sum > 0:
            offsets_to_try.append(sec_len - table_mip_sum)

        mip_set = set(mip_table_offsets)
        max_pad = max(512, mips * 128 + 256)
        for off in dict.fromkeys(offsets_to_try):
            if off < 16 or off + mip0_size > sec_len:
                continue
            rem = sec_len - off
            exact_or_padded = (
                rem == total_mips
                or rem == total_mips_aligned16
                or rem == mip0_size
                or (table_mip_sum > 0 and abs(rem - table_mip_sum) <= max_pad)
                or abs(rem - total_mips) <= max_pad
                or abs(rem - total_mips_aligned16) <= max_pad
                or (mips == 1 and rem <= mip0_size + max_pad)
                or (off in mip_set and rem >= total_mips and rem <= total_mips_aligned16 + max_pad)
            )
            if exact_or_padded:
                pixels = section[off : off + mip0_size]
                rgba = (
                    _decode_dxt_blocks(pixels, width, height, fmt)
                    if fmt in ("DXT1", "DXT3", "DXT5")
                    else _decode_raw_pixels(pixels, width, height, fmt)
                )
                return width, height, rgba

    return None


def decode_rx3_textures(data: bytes) -> list[tuple[int, int, bytes]]:
    """Extrai todas as texturas 2D válidas de um container RX3 (`RX3l` / `RX3b`)."""
    if len(data) < 16:
        return []
    magic = data[:4]
    if magic == b"RX3l":
        endian = "<"
    elif magic == b"RX3b":
        endian = ">"
    else:
        return []

    _unk, _arc_size, count = struct.unpack_from(f"{endian}III", data, 4)
    if count <= 0 or count > 512:
        return []

    textures: list[tuple[int, int, bytes]] = []
    pos = 16
    for _ in range(count):
        if pos + 16 > len(data):
            break
        sec_type, sec_off, sec_size, _pad = struct.unpack_from(f"{endian}IIII", data, pos)
        pos += 16
        if sec_off == 0 or sec_size < 16 or sec_off >= len(data):
            continue
        end_off = min(len(data), sec_off + sec_size)
        if end_off - sec_off < 16:
            continue
        chunk = data[sec_off:end_off]
        decoded = _decode_rx3_texture_section(chunk, endian)
        if decoded is not None:
            textures.append(decoded)
    return textures


def decode_asset_to_pngs(data: bytes) -> list[tuple[int, int, bytes]]:
    """Converte bytes brutos de um asset (`.png`, `.dds`, `.rx3`) para lista de `(w, h, png_bytes)`."""
    if not data:
        return []

    def _decode_slice(buf: bytes) -> list[tuple[int, int, bytes]]:
        if buf.startswith(b"\x89PNG\r\n\x1a\n"):
            if len(buf) >= 24 and buf[12:16] == b"IHDR":
                w, h = struct.unpack_from(">II", buf, 16)
                return [(w, h, buf)]
            return [(0, 0, buf)]
        if buf.startswith(b"DDS "):
            dec = decode_dds_to_rgba(buf)
            if dec is None:
                return []
            w, h, rgba = dec
            return [(w, h, rgba_to_png(w, h, rgba))]
        if buf[:4] in (b"RX3l", b"RX3b"):
            textures = decode_rx3_textures(buf)
            return [(w, h, rgba_to_png(w, h, rgba)) for w, h, rgba in textures]
        return []

    direct = _decode_slice(data)
    if direct:
        return direct

    # Fallback: alguns wrappers EA têm cabeçalho de 4..64 bytes antes do DDS/RX3/PNG
    head = data[:128]
    for marker in (b"DDS ", b"RX3l", b"RX3b", b"\x89PNG\r\n\x1a\n"):
        idx = head.find(marker)
        if idx > 0:
            res = _decode_slice(data[idx:])
            if res:
                return res
    return []


# ---------------------------------------------------------------------------
# Resolução de caminhos de assets do FIFA 14 + Cache em disco
# ---------------------------------------------------------------------------


def _cache_dir(project_id: str) -> Path:
    if not SAFE_PROJECT_ID.match(project_id):
        raise ValueError("Identificador de projeto inválido.")
    root = (PROJECTS_DIR / f"{project_id}_assets" / "_game_cache").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _dedupe_locs(locs: list[AssetLocation]) -> list[AssetLocation]:
    seen: set[AssetLocation] = set()
    out: list[AssetLocation] = []
    for loc in locs:
        if loc not in seen:
            seen.add(loc)
            out.append(loc)
    return out


def _iter_club_crest_locs(index: GameAssetIndex, teamid: int, assetid: int | None = None) -> list[AssetLocation]:
    ids = [teamid]
    if assetid and assetid != teamid and assetid > 0:
        ids.append(assetid)
    candidates: list[str] = []
    for tid in ids:
        candidates.extend(
            [
                f"data/ui/imgassets/crest/l{tid}.dds",
                f"data/ui/imgassets/crest/l{tid}.png",
                f"data/ui/imgassets/crest/l{tid}.rx3",
                f"data/ui/imgassets/crest/l{tid}_0.dds",
                f"data/ui/imgassets/crest/l{tid}_0.rx3",
                f"data/ui/imgassets/crest/256x256/l{tid}.dds",
                f"data/ui/imgassets/crest/256x256/l{tid}.png",
                f"data/ui/imgassets/crest/light/l{tid}.dds",
                f"data/ui/imgassets/crest/light/l{tid}.png",
                f"data/ui/imgassets/crest/light/l{tid}.rx3",
                f"data/ui/imgassets/crest/dark/l{tid}.dds",
                f"data/ui/imgassets/crest/dark/l{tid}.png",
                f"data/ui/imgassets/crest/dark/l{tid}.rx3",
                f"data/ui/imgassets/crest/128x128/l{tid}.dds",
                f"data/ui/imgassets/crest/128x128/l{tid}.png",
                f"data/ui/imgassets/crest/128x128/l{tid}.rx3",
                f"data/ui/imgassets/crest50x50/l{tid}.dds",
                f"data/ui/imgassets/crest50x50/l{tid}.png",
                f"data/ui/imgassets/crest50x50/l{tid}.rx3",
                f"data/ui/imgassets/crest50x50/light/l{tid}.dds",
                f"data/ui/imgassets/crest50x50/light/l{tid}.png",
                f"data/ui/imgassets/crest50x50/dark/l{tid}.dds",
                f"data/ui/imgassets/crest50x50/dark/l{tid}.png",
                f"data/ui/imgassets/crest/50x50/l{tid}.dds",
                f"data/ui/imgassets/crest/50x50/l{tid}.png",
                f"data/ui/imgassets/crest32x32/l{tid}.dds",
                f"data/ui/imgassets/crest32x32/l{tid}.png",
                f"data/ui/imgassets/crest32x32/l{tid}.rx3",
                f"data/ui/imgassets/crest/32x32/l{tid}.dds",
                f"data/ui/imgassets/crest16x16/l{tid}.dds",
                f"data/ui/imgassets/crest16x16/l{tid}.png",
                f"data/ui/imgassets/crest/t{tid}.dds",
                f"data/ui/imgassets/crest/t{tid}.rx3",
                f"data/ui/imgassets/crest/m{tid}.dds",
                f"data/ui/imgassets/crest/s{tid}.dds",
                f"data/ui/imgassets/crest/{tid}.dds",
                f"data/ui/imgassets/crest/{tid}.png",
                f"data/ui/imgassets/crest/{tid}.rx3",
            ]
        )
    locs = index.lookup_all(*candidates)
    for tid in ids:
        for prefix in ("l", "t", ""):
            for suffix in ("", "_0"):
                for ext in ("dds", "png", "rx3"):
                    locs.extend(index.lookup_basename_all(f"{prefix}{tid}{suffix}.{ext}", must_contain=("crest",)))
    return _dedupe_locs(locs)


def _iter_league_logo_locs(index: GameAssetIndex, leagueid: int, slot: str) -> list[AssetLocation]:
    if slot == "banner":
        candidates = [
            f"data/ui/imgassets/leagues/l{leagueid}_banner.dds",
            f"data/ui/imgassets/leagues/b{leagueid}.dds",
            f"data/ui/imgassets/leaguelogos/b{leagueid}.dds",
            f"data/ui/imgassets/leaguebanners/l{leagueid}.dds",
            f"data/ui/imgassets/matchbanner/l{leagueid}.dds",
            f"data/ui/imgassets/leagues/l{leagueid}_banner.png",
            f"data/ui/imgassets/leagues/b{leagueid}.png",
            f"data/ui/imgassets/leagues/b{leagueid}.rx3",
        ]
        locs = index.lookup_all(*candidates)
        for name in (f"b{leagueid}.dds", f"l{leagueid}_banner.dds", f"b{leagueid}.png", f"l{leagueid}_banner.png"):
            locs.extend(index.lookup_basename_all(name, must_contain=("league", "comp", "banner")))
        return _dedupe_locs(locs)

    candidates = [
        f"data/ui/imgassets/leagues/l{leagueid}.dds",
        f"data/ui/imgassets/leagues/l{leagueid}.png",
        f"data/ui/imgassets/leagues/l{leagueid}.rx3",
        f"data/ui/imgassets/leagues/256x256/l{leagueid}.dds",
        f"data/ui/imgassets/leaguelogos/l{leagueid}.dds",
        f"data/ui/imgassets/leaguelogos/l{leagueid}.png",
        f"data/ui/imgassets/leaguelogos/l{leagueid}.rx3",
        f"data/ui/imgassets/compobj/l{leagueid}.dds",
        f"data/ui/imgassets/compobj/l{leagueid}.png",
        f"data/ui/imgassets/compobj/l{leagueid}.rx3",
        f"data/ui/imgassets/crest/league/l{leagueid}.dds",
        f"data/ui/imgassets/leagues/light/l{leagueid}.dds",
        f"data/ui/imgassets/leagues/dark/l{leagueid}.dds",
    ]
    locs = index.lookup_all(*candidates)
    for ext in ("dds", "png", "rx3"):
        locs.extend(index.lookup_basename_all(f"l{leagueid}.{ext}", must_contain=("league", "compobj")))
    return _dedupe_locs(locs)


def _iter_miniface_locs(index: GameAssetIndex, playerid: int, headassetid: int = 0) -> list[AssetLocation]:
    candidates: list[str] = []
    ids = [playerid]
    if headassetid > 0 and headassetid != playerid:
        ids.append(headassetid)
    for pid in ids:
        candidates.extend(
            [
                f"data/ui/imgassets/heads/2dheads/p{pid}.dds",
                f"data/ui/imgassets/heads/2dheads/p{pid}.png",
                f"data/ui/imgassets/heads/2dheads/p{pid}.rx3",
                f"data/ui/imgassets/heads/2dheads/p{pid}_0.dds",
                f"data/ui/imgassets/heads/2dheads/p{pid}_0.png",
                f"data/ui/imgassets/heads/2dheads/p{pid}_0.rx3",
                f"data/ui/imgassets/heads/2dheads/{pid}.dds",
                f"data/ui/imgassets/heads/2dheads/{pid}.png",
                f"data/ui/imgassets/heads/2dheads/small/p{pid}.dds",
                f"data/ui/imgassets/heads/2dheads/large/p{pid}.dds",
                f"data/ui/imgassets/heads/p{pid}.dds",
                f"data/ui/imgassets/heads/p{pid}.png",
                f"data/ui/imgassets/heads/p{pid}.rx3",
                f"data/ui/imgassets/heads/p{pid}_0.dds",
                f"data/ui/imgassets/heads/p{pid}_0.rx3",
                f"data/ui/imgassets/heads/2d/p{pid}.dds",
                f"data/ui/imgassets/heads/128x128/p{pid}.dds",
                f"data/ui/imgassets/heads/128x128/p{pid}.png",
                f"data/ui/imgassets/heads/128x128/p{pid}.rx3",
                f"data/ui/imgassets/heads/256x256/p{pid}.dds",
                f"data/ui/imgassets/heads/256x256/p{pid}.png",
                f"data/ui/imgassets/heads/256x256/p{pid}.rx3",
                f"data/ui/imgassets/heads/50x50/p{pid}.dds",
                f"data/ui/imgassets/heads/50x50/p{pid}.png",
                f"data/ui/imgassets/heads/{pid}.dds",
                f"data/ui/imgassets/players/p{pid}.dds",
                f"data/ui/imgassets/players/p{pid}.png",
                f"data/ui/imgassets/players/{pid}.dds",
                f"data/ui/imgassets/playerheads/p{pid}.dds",
                f"data/ui/imgassets/minifaces/p{pid}.dds",
                f"data/ui/imgassets/minifaces/{pid}.dds",
                # Pasta data/sceneassets/faces/ (arquivos soltos, .big, .bh ou .zdata)
                f"data/sceneassets/faces/p{pid}.dds",
                f"data/sceneassets/faces/p{pid}.png",
                f"data/sceneassets/faces/p{pid}.rx3",
                f"data/sceneassets/faces/p{pid}_0.dds",
                f"data/sceneassets/faces/p{pid}_0.png",
                f"data/sceneassets/faces/p{pid}_0.rx3",
                f"data/sceneassets/faces/{pid}.dds",
                f"data/sceneassets/faces/{pid}.png",
                f"data/sceneassets/faces/{pid}.rx3",
                f"data/sceneassets/faces/{pid}_0.dds",
                f"data/sceneassets/faces/{pid}_0.png",
                f"data/sceneassets/faces/{pid}_0.rx3",
                f"data/sceneassets/faces/face_{pid}.dds",
                f"data/sceneassets/faces/face_{pid}.png",
                f"data/sceneassets/faces/face_{pid}.rx3",
                f"data/sceneassets/faces/face_{pid}_0.rx3",
                f"data/sceneassets/faces/face_{pid}_0_textures.rx3",
                f"data/sceneassets/faces/face_{pid}_0_0_0_0_0_0_0_0_textures.rx3",
                f"data/sceneassets/faces/head_{pid}_0.rx3",
                f"data/sceneassets/faces/head_{pid}_0_0_0_0_textures.rx3",
                f"data/sceneassets/faces/miniface_{pid}.dds",
                f"data/sceneassets/faces/miniface_{pid}.png",
                f"data/sceneassets/faces/miniface_{pid}.rx3",
                f"data/sceneassets/heads/p{pid}.dds",
                f"data/sceneassets/heads/p{pid}.png",
                f"data/sceneassets/heads/p{pid}.rx3",
                f"data/sceneassets/heads/{pid}.dds",
            ]
        )
    locs = index.lookup_all(*candidates)
    for pid in ids:
        for ext in (".dds", ".png", ".rx3"):
            locs.extend(index.lookup_prefix_all(f"data/sceneassets/faces/p{pid}", ext))
            locs.extend(index.lookup_prefix_all(f"data/sceneassets/faces/face_{pid}_", ext))
            locs.extend(index.lookup_prefix_all(f"data/sceneassets/faces/{pid}_", ext))
        for prefix in ("p", "", "face_", "miniface_"):
            for suffix in ("", "_0"):
                for ext in ("dds", "png", "rx3"):
                    locs.extend(
                        index.lookup_basename_all(
                            f"{prefix}{pid}{suffix}.{ext}",
                            must_contain=("head", "2dhead", "miniface", "player", "face"),
                        )
                    )
    return _dedupe_locs(locs)


def _iter_kit_locs(
    index: GameAssetIndex,
    teamid: int,
    kit_type: str,
    assetid: int | None = None,
    year: int | None = None,
) -> list[AssetLocation]:
    knum = KIT_TYPE_TO_NUM.get(kit_type)
    if knum is None:
        return []
    ids = [teamid]
    if assetid and assetid != teamid and assetid > 0:
        ids.append(assetid)

    locs: list[AssetLocation] = []
    for tid in ids:
        cands: list[str] = []
        if year is not None and year >= 0:
            cands.append(f"data/sceneassets/kit/kit_{tid}_{knum}_{year}.rx3")
        cands.extend(
            [
                f"data/sceneassets/kit/kit_{tid}_{knum}_0.rx3",
                f"data/sceneassets/kit/kit_{tid}_{knum}_2014.rx3",
                f"data/sceneassets/kit/kit_{tid}_{knum}_2013.rx3",
                f"data/ui/imgassets/kits/j{knum}_{tid}.dds",
                f"data/ui/imgassets/kits/j{knum}_{tid}_0.dds",
            ]
        )
        locs.extend(index.lookup_all(*cands))
        locs.extend(index.lookup_prefix_all(f"data/sceneassets/kit/kit_{tid}_{knum}_", ".rx3"))
        locs.extend(index.lookup_basename_all(f"kit_{tid}_{knum}_0.rx3"))
    return _dedupe_locs(locs)


def _extract_first_valid(
    idx: GameAssetIndex,
    project_id: str | None,
    cache_key: str,
    locs: list[AssetLocation],
    frame: int = 0,
) -> tuple[Path, int, list[dict[str, int]]] | None:
    if not locs:
        return None

    cdir: Path | None = None
    meta_file: Path | None = None
    if project_id:
        cdir = _cache_dir(project_id)
        meta_file = (cdir / f"{cache_key}.meta.json").resolve()
        if not meta_file.is_relative_to(cdir):
            return None
        if meta_file.is_file():
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                frames = meta.get("frames", [])
                count = int(meta.get("count", len(frames)))
                if count > 0:
                    fidx = max(0, min(frame, count - 1))
                    png_path = (cdir / f"{cache_key}_f{fidx}.png").resolve()
                    if png_path.is_relative_to(cdir) and png_path.is_file():
                        return png_path, count, frames
            except (OSError, ValueError, TypeError):
                pass

    miss_id = (idx.cache_key, cache_key)
    with _INDEX_LOCK:
        if miss_id in _MISS_CACHE:
            return None

    for loc in locs:
        raw = _read_location_bytes(loc)
        if not raw:
            continue
        pngs = decode_asset_to_pngs(raw)
        if not pngs:
            continue

        if cdir is None or meta_file is None:
            return (Path(""), len(pngs), [{"index": i, "width": w, "height": h} for i, (w, h, _b) in enumerate(pngs)])

        frames_meta: list[dict[str, int]] = []
        for i, (w, h, png_bytes) in enumerate(pngs):
            target = (cdir / f"{cache_key}_f{i}.png").resolve()
            if target.is_relative_to(cdir):
                target.write_bytes(png_bytes)
                frames_meta.append({"index": i, "width": w, "height": h})

        if not frames_meta:
            continue
        meta_file.write_text(
            json.dumps({"count": len(frames_meta), "frames": frames_meta}, ensure_ascii=False),
            encoding="utf-8",
        )
        chosen = max(0, min(frame, len(frames_meta) - 1))
        chosen_path = (cdir / f"{cache_key}_f{chosen}.png").resolve()
        if chosen_path.is_file():
            return chosen_path, len(frames_meta), frames_meta

    with _INDEX_LOCK:
        _MISS_CACHE.add(miss_id)
    return None


def has_club_crest(
    conn: sqlite3.Connection,
    teamid: int,
    assetid: int | None = None,
    project_id: str | None = None,
) -> bool:
    idx = get_game_index(conn)
    if idx is None:
        return False
    locs = _iter_club_crest_locs(idx, teamid, assetid)
    return _extract_first_valid(idx, project_id, f"crest_{teamid}", locs, frame=0) is not None


def has_league_logo(
    conn: sqlite3.Connection,
    leagueid: int,
    slot: str = "main",
    project_id: str | None = None,
) -> bool:
    idx = get_game_index(conn)
    if idx is None:
        return False
    locs = _iter_league_logo_locs(idx, leagueid, slot)
    return _extract_first_valid(idx, project_id, f"league_{leagueid}_{slot}", locs, frame=0) is not None


def has_player_miniface(
    conn: sqlite3.Connection,
    playerid: int,
    headassetid: int = 0,
    project_id: str | None = None,
) -> bool:
    idx = get_game_index(conn)
    if idx is None:
        return False
    locs = _iter_miniface_locs(idx, playerid, headassetid)
    return _extract_first_valid(idx, project_id, f"face_{playerid}", locs, frame=0) is not None


def has_kit_asset(
    conn: sqlite3.Connection,
    teamid: int,
    kit_type: str,
    assetid: int | None = None,
    year: int | None = None,
) -> bool:
    idx = get_game_index(conn)
    return idx is not None and bool(_iter_kit_locs(idx, teamid, kit_type, assetid, year))


def get_club_crest_png(
    conn: sqlite3.Connection,
    project_id: str,
    teamid: int,
    assetid: int | None = None,
) -> Path | None:
    idx = get_game_index(conn)
    if idx is None:
        return None
    locs = _iter_club_crest_locs(idx, teamid, assetid)
    res = _extract_first_valid(idx, project_id, f"crest_{teamid}", locs, frame=0)
    return res[0] if res else None


def get_league_logo_png(
    conn: sqlite3.Connection,
    project_id: str,
    leagueid: int,
    slot: str = "main",
) -> Path | None:
    idx = get_game_index(conn)
    if idx is None:
        return None
    locs = _iter_league_logo_locs(idx, leagueid, slot)
    res = _extract_first_valid(idx, project_id, f"league_{leagueid}_{slot}", locs, frame=0)
    return res[0] if res else None


def get_player_miniface_png(
    conn: sqlite3.Connection,
    project_id: str,
    playerid: int,
    headassetid: int = 0,
) -> Path | None:
    idx = get_game_index(conn)
    if idx is None:
        return None
    locs = _iter_miniface_locs(idx, playerid, headassetid)
    res = _extract_first_valid(idx, project_id, f"face_{playerid}", locs, frame=0)
    return res[0] if res else None


def get_kit_texture_png(
    conn: sqlite3.Connection,
    project_id: str,
    teamid: int,
    kit_type: str,
    frame: int = 0,
    assetid: int | None = None,
    year: int | None = None,
) -> tuple[Path, int, list[dict[str, int]]] | None:
    idx = get_game_index(conn)
    if idx is None:
        return None
    locs = _iter_kit_locs(idx, teamid, kit_type, assetid=assetid, year=year)
    return _extract_first_valid(idx, project_id, f"kit_{teamid}_{kit_type}", locs, frame=frame)


def get_kit_texture_info(
    conn: sqlite3.Connection,
    project_id: str,
    teamid: int,
    kit_type: str,
    assetid: int | None = None,
    year: int | None = None,
) -> dict[str, Any]:
    """Retorna metadados de texturas reais de um kit (extrai em cache na 1ª visita)."""
    res = get_kit_texture_png(
        conn,
        project_id,
        teamid,
        kit_type,
        frame=0,
        assetid=assetid,
        year=year,
    )
    if res is None:
        return {"has_game_kit": False, "frame_count": 0, "frames": []}
    _path, count, frames = res
    return {"has_game_kit": True, "frame_count": count, "frames": frames}


def _trace_locs(locs: list[AssetLocation], limit: int = 8) -> dict[str, Any]:
    attempts: list[dict[str, Any]] = []
    decoded_ok = False
    for loc in locs[:limit]:
        raw: bytes | None = None
        raw_head_hex = ""
        decomp_head_hex = ""
        png_count = 0
        error: str | None = None
        try:
            raw = _read_raw_location_bytes(loc)
            if raw is not None:
                raw_head_hex = raw[:16].hex()
                dec = maybe_decompress(raw)
                decomp_head_hex = dec[:16].hex()
                pngs = decode_asset_to_pngs(dec)
                png_count = len(pngs)
                if png_count > 0:
                    decoded_ok = True
        except OSError as exc:
            error = str(exc)

        attempts.append(
            {
                "virtual_path": loc.virtual_path,
                "source": (
                    str(loc.loose_path.name)
                    if loc.loose_path is not None
                    else (f"{loc.big_path.name}@{loc.offset}+{loc.size}" if loc.big_path else "unknown")
                ),
                "raw_size": len(raw) if raw is not None else 0,
                "raw_head_hex": raw_head_hex,
                "decomp_head_hex": decomp_head_hex,
                "decoded_pngs": png_count,
                "error": error,
            }
        )
    return {
        "candidate_count": len(locs),
        "decoded_ok": decoded_ok,
        "attempts": attempts,
    }


def diagnose_project_assets(
    conn: sqlite3.Connection,
    *,
    teamid: int | None = 241,
    playerid: int | None = 158023,
    leagueid: int | None = None,
) -> dict[str, Any]:
    """Executa diagnóstico somente-leitura da indexação `.big`/`.zdata`/`.bh` e resolução de assets."""
    game_dir = find_game_dir(conn)
    idx = get_game_index(conn)
    if idx is None:
        return {
            "found": False,
            "game_dir": str(game_dir) if game_dir else None,
            "loose_count": 0,
            "bh_hash_count": 0,
            "toc_path_count": 0,
            "archive_stats": [],
            "probes": {},
        }

    probes: dict[str, Any] = {}
    if teamid is not None and teamid > 0:
        probes[f"club_{teamid}"] = _trace_locs(_iter_club_crest_locs(idx, teamid))
    if playerid is not None and playerid > 0:
        headassetid = 0
        try:
            prow = conn.execute("SELECT headassetid FROM players WHERE playerid = ?", (playerid,)).fetchone()
            if prow is not None and prow["headassetid"] is not None:
                headassetid = int(prow["headassetid"])
        except sqlite3.Error:
            headassetid = 0
        probes[f"player_{playerid}"] = _trace_locs(_iter_miniface_locs(idx, playerid, headassetid))
    if leagueid is not None and leagueid > 0:
        probes[f"league_{leagueid}"] = _trace_locs(_iter_league_logo_locs(idx, leagueid, "main"))

    return {
        "found": True,
        "game_dir": str(idx.game_dir),
        "loose_count": idx.loose_count,
        "bh_hash_count": len(idx.bh_entries),
        "toc_path_count": len(idx.entries),
        "archive_stats": idx.archive_stats,
        "probes": probes,
    }
