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


def _looks_like_ea_compressed_or_asset(head: bytes) -> bool:
    if len(head) < 4:
        return False
    if any(head.startswith(m) for m in _KNOWN_ASSET_MAGICS):
        return True
    if len(head) >= 6:
        if head[1] == 0xFB and (head[0] & 0x1E) == 0x10:
            return True
        if head[:2] in (b"\x78\x9c", b"\x78\xda", b"\x78\x01"):
            return True
        for prefix_off in (4, 8):
            if len(head) >= prefix_off + 2:
                if head[prefix_off + 1] == 0xFB and (head[prefix_off] & 0x1E) == 0x10:
                    return True
                if head[prefix_off : prefix_off + 2] in (b"\x78\x9c", b"\x78\xda", b"\x78\x01"):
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

        dlc_dir = self.game_dir / "dlc"
        if dlc_dir.is_dir():
            try:
                for dlc_sub in sorted(dlc_dir.iterdir()):
                    if not dlc_sub.is_dir():
                        continue
                    for sub in ("ui", "sceneassets"):
                        cand = dlc_sub / "data" / sub
                        if cand.is_dir():
                            loose_roots.append((cand, f"data/{sub}"))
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
            except OSError:
                continue

        # 2. Arquivos .big e .bh (patches/i68 Regenerator atualizam o .bh mesmo quando o .big mantém TOC BIGF)
        big_files: list[Path] = []
        try:
            candidates: list[Path] = []
            for p in self.game_dir.iterdir():
                if p.is_file() and p.suffix.lower() == ".big":
                    candidates.append(p)
            data_dir = self.game_dir / "data"
            if data_dir.is_dir():
                for p in data_dir.iterdir():
                    if p.is_file() and p.suffix.lower() == ".big":
                        candidates.append(p)
            if dlc_dir.is_dir():
                for p in dlc_dir.rglob("*"):
                    if p.is_file() and p.suffix.lower() == ".big":
                        candidates.append(p)

            def _sort_key(p: Path) -> tuple[int, str]:
                s = str(p).lower()
                n = p.name.lower()
                if "patch" in s:
                    return (0, n)
                if "dlc" in s:
                    return (1, n)
                if n == "data3.big":
                    return (2, n)
                if n.startswith("data"):
                    return (3, n)
                return (4, n)

            seen_big: set[Path] = set()
            for bf in sorted(candidates, key=_sort_key):
                res = bf.resolve()
                if res not in seen_big and res.is_file():
                    seen_big.add(res)
                    big_files.append(res)
        except OSError:
            big_files = []

        for big_path in big_files:
            # Sempre indexa o .bh correspondente (quando existir), mesmo que o .big tenha cabeçalho BIGF/BIG4
            bh_path = _find_matching_bh(big_path)
            if bh_path is not None:
                self._index_bh_archive(bh_path, big_path)
            self._index_big_archive(big_path)

    def _index_big_archive(self, big_path: Path) -> bool:
        try:
            file_size = big_path.stat().st_size
            if file_size < 16:
                return False
            with big_path.open("rb") as f:
                header = f.read(16)
                magic = header[:4]
                if magic not in (b"BIGF", b"BIG4"):
                    return False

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
                    return False

                toc_bytes = f.read(max(0, toc_limit - 16))
        except OSError:
            return False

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
            if not vpath.startswith("data/") and vpath.startswith(("ui/", "sceneassets/")):
                vpath = f"data/{vpath}"
            self._register(
                AssetLocation(
                    virtual_path=vpath,
                    big_path=big_path,
                    offset=entry_off,
                    size=entry_size,
                )
            )
            parsed += 1
        return parsed > 0

    def _index_bh_archive(self, bh_path: Path, big_path: Path) -> None:
        try:
            data = bh_path.read_bytes()
            big_size = big_path.stat().st_size
        except OSError:
            return
        if len(data) < 16 or big_size <= 0:
            return

        start = 16
        count = 0
        endian = "<"
        if data[:4] in (b"BIG4", b"BIGF", b"BINF"):
            count_le = struct.unpack_from("<I", data, 8)[0]
            count_be = struct.unpack_from(">I", data, 8)[0]
            exact_le = 0 < count_le <= 400_000 and start + count_le * 12 == len(data)
            exact_be = 0 < count_be <= 400_000 and start + count_be * 12 == len(data)
            if exact_le:
                count, endian = count_le, "<"
            elif exact_be:
                count, endian = count_be, ">"
            elif 0 < count_le <= 400_000 and start + count_le * 12 <= len(data):
                count, endian = count_le, "<"
            elif 0 < count_be <= 400_000 and start + count_be * 12 <= len(data):
                count, endian = count_be, ">"
            else:
                return
        else:
            count_le = struct.unpack_from("<I", data, 0)[0]
            count_be = struct.unpack_from(">I", data, 0)[0]
            start = 4
            if 0 < count_le <= 400_000 and start + count_le * 12 == len(data):
                count, endian = count_le, "<"
            elif 0 < count_be <= 400_000 and start + count_be * 12 == len(data):
                count, endian = count_be, ">"
            elif 0 < count_le <= 400_000 and start + count_le * 12 <= len(data):
                count, endian = count_le, "<"
            else:
                return

        layout = _detect_bh_layout(data, start, count, endian, big_path, big_size)
        if layout is None:
            return
        use_endian, off_is_v1, shift_bits = layout

        for i in range(count):
            off = start + i * 12
            h, v1, v2 = struct.unpack_from(f"{use_endian}III", data, off)
            raw_off, raw_size = (v1, v2) if off_is_v1 else (v2, v1)
            real_off = raw_off << shift_bits
            if raw_size <= 0 or real_off + raw_size > big_size:
                # Fallback pontual caso uma entrada isolada não esteja deslocada
                if shift_bits and raw_off + raw_size <= big_size:
                    real_off = raw_off
                else:
                    continue
            self.bh_entries.setdefault(h, []).append(
                BhHashEntry(big_path=big_path, offset=real_off, size=raw_size)
            )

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


def _find_matching_bh(big_path: Path) -> Path | None:
    direct = big_path.with_suffix(".bh")
    if direct.is_file():
        return direct
    target_stem = big_path.stem.lower()
    try:
        for p in big_path.parent.iterdir():
            if p.is_file() and p.suffix.lower() == ".bh" and p.stem.lower() == target_stem:
                return p
    except OSError:
        pass
    return None


def _detect_bh_layout(
    data: bytes,
    start: int,
    count: int,
    endian: str,
    big_path: Path,
    big_size: int,
) -> tuple[str, bool, int] | None:
    """Detecta automaticamente ordem dos campos (offset vs size), shift << 4 e endianness do .bh."""
    if count <= 0:
        return None
    sample_n = min(count, 400)
    step = max(1, count // sample_n)
    endians = (endian, ">" if endian == "<" else "<")

    best_score: tuple[int, int, int] = (-1, -1, -1)
    best_cfg: tuple[str, bool, int] | None = None

    try:
        f = big_path.open("rb")
    except OSError:
        f = None

    try:
        for cand_endian in endians:
            rows = [
                struct.unpack_from(f"{cand_endian}III", data, start + i * 12)
                for i in range(0, count, step)
            ]
            for off_is_v1 in (True, False):
                for shift_bits in (0, 4):
                    valid_count = 0
                    plausible_sizes = 0
                    max_off = 0
                    magic_hits = 0
                    magic_checks = 0

                    for _h, v1, v2 in rows:
                        raw_off, raw_size = (v1, v2) if off_is_v1 else (v2, v1)
                        real_off = raw_off << shift_bits
                        if raw_size <= 0 or real_off + raw_size > big_size:
                            continue
                        valid_count += 1
                        if 8 <= raw_size <= 32 * 1024 * 1024:
                            plausible_sizes += 1
                        if real_off > max_off:
                            max_off = real_off
                        if f is not None and magic_checks < 16 and raw_size >= 16:
                            magic_checks += 1
                            try:
                                f.seek(real_off)
                                head = f.read(16)
                                if _looks_like_ea_compressed_or_asset(head):
                                    magic_hits += 1
                            except OSError:
                                pass

                    if valid_count == 0:
                        continue

                    # Penaliza fortemente layout com shift=0 se max_off é minúsculo frente a big_size e shift=4 alcança mais
                    reach_bonus = 1 if (shift_bits == 4 and max_off > big_size // 8) else 0
                    prefer_raw = 1 if shift_bits == 0 else 0
                    score = (
                        magic_hits * 1000 + valid_count * 10 + plausible_sizes,
                        valid_count,
                        prefer_raw if magic_hits > 0 else reach_bonus,
                    )
                    if cand_endian == endian:
                        score = (score[0] + 5, score[1], score[2])

                    if score > best_score:
                        best_score = score
                        best_cfg = (cand_endian, off_is_v1, shift_bits)
    finally:
        if f is not None:
            f.close()

    return best_cfg


_INDEX_LOCK = threading.Lock()
_INDEX_CACHE: dict[str, GameAssetIndex] = {}
_MISS_CACHE: set[tuple[str, str]] = set()


def _ea_hash(path: str, seed: int = 0, use_xor: bool = False) -> int:
    h = seed & 0xFFFFFFFF
    if use_xor:
        for ch in path:
            h = ((h * 33) ^ ord(ch)) & 0xFFFFFFFF
    else:
        for ch in path:
            h = ((h * 33) + ord(ch)) & 0xFFFFFFFF
    return h


def _candidate_ea_hashes(norm_path: str) -> tuple[int, ...]:
    variants = [norm_path]
    if norm_path.startswith("data/"):
        variants.append(norm_path[5:])
    hashes: list[int] = []
    for vp in variants:
        for seed in (5381, 0):
            hashes.append(_ea_hash(vp, seed, False))
            hashes.append(_ea_hash(vp, seed, True))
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

    for cand in roots:
        if not cand.is_dir():
            continue
        if (cand / "data0.big").is_file() or (cand / "data3.big").is_file() or (cand / "data0.bh").is_file() or (cand / "data3.bh").is_file():
            return cand
        if (cand / "data" / "ui").is_dir() or (cand / "data" / "sceneassets").is_dir():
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


# ---------------------------------------------------------------------------
# Descompressão (RefPack 0x10FB / zlib / ChunkZip)
# ---------------------------------------------------------------------------


def decompress_refpack(data: bytes) -> bytes:
    """Descomprime fluxo EA RefPack (QFS, magic `0x10FB` / `0x90FB`)."""
    if len(data) < 6:
        return data
    b0, b1 = data[0], data[1]
    if b1 != 0xFB or (b0 & 0x1E) != 0x10:
        return data

    pos = 2
    size_bytes = 4 if (b0 & 0x80) else 3
    if b0 & 0x01:
        pos += size_bytes
    if pos + size_bytes > len(data):
        return data
    uncompressed_size = int.from_bytes(data[pos : pos + size_bytes], "big")
    pos += size_bytes
    if uncompressed_size <= 0 or uncompressed_size > 128 * 1024 * 1024:
        return data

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

    return bytes(out)


def _decompress_zlib_chunks(data: bytes) -> bytes | None:
    out = bytearray()
    pos = 0
    n = len(data)
    while pos < n - 2:
        if data[pos : pos + 2] in (b"\x78\x9c", b"\x78\xda", b"\x78\x01"):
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
        nxt_9c = data.find(b"\x78\x9c", pos + 1)
        nxt_da = data.find(b"\x78\xda", pos + 1)
        cands = [x for x in (nxt_9c, nxt_da) if x >= 0]
        if not cands:
            break
        pos = min(cands)
    return bytes(out) if out else None


def maybe_decompress(data: bytes) -> bytes:
    if len(data) < 6:
        return data
    if any(data.startswith(m) for m in (b"DDS ", b"RX3l", b"RX3b", b"\x89PNG\r\n\x1a\n")):
        return data

    if data[1] == 0xFB and (data[0] & 0x1E) == 0x10:
        dec = decompress_refpack(data)
        if dec != data:
            return dec

    if data[:2] in (b"\x78\x9c", b"\x78\xda", b"\x78\x01"):
        try:
            return zlib.decompress(data)
        except zlib.error:
            pass

    hdr8 = data[:8].lower()
    if hdr8.startswith((b"chunkzip", b"chunkref")) or data[:4] == b"CHNK":
        z_out = _decompress_zlib_chunks(data)
        if z_out:
            return z_out
        # Tenta RefPack dentro de wrappers ChunkZip/ChunkRef
        for idx in range(8, min(len(data) - 6, 512)):
            if data[idx + 1] == 0xFB and (data[idx] & 0x1E) == 0x10:
                dec = decompress_refpack(data[idx:])
                if len(dec) > 16 and any(dec.startswith(m) for m in (b"DDS ", b"RX3l", b"RX3b", b"\x89PNG\r\n\x1a\n")):
                    return dec

    # Cabeçalho EA de tamanho (4 ou 8 bytes) antes de RefPack ou zlib
    for prefix_off in (4, 8):
        if len(data) <= prefix_off + 6:
            break
        sub = data[prefix_off:]
        if sub[1] == 0xFB and (sub[0] & 0x1E) == 0x10:
            dec = decompress_refpack(sub)
            if len(dec) >= 16 and (dec != sub):
                return dec
        if sub[:2] in (b"\x78\x9c", b"\x78\xda", b"\x78\x01"):
            try:
                return zlib.decompress(sub)
            except zlib.error:
                pass
    return data


def _read_location_bytes(loc: AssetLocation) -> bytes | None:
    try:
        if loc.loose_path is not None:
            raw = loc.loose_path.read_bytes()
        elif loc.big_path is not None and loc.size > 0:
            with loc.big_path.open("rb") as f:
                f.seek(loc.offset)
                raw = f.read(loc.size)
        else:
            return None
        return maybe_decompress(raw)
    except OSError:
        return None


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
        0x14: "R5G6B5",
        0x15: "BGRA8888",
        0x16: "BGRA8888",
        0x19: "A4R4G4B4",
    }

    candidates: list[tuple[int, int, str, int]] = []

    fmt_b = section[4]
    w_a, h_a, _d_a = struct.unpack_from(f"{endian}HHH", section, 8)
    if fmt_b in fmt_map and 4 <= w_a <= 4096 and 4 <= h_a <= 4096:
        for raw_mips in (section[14], section[13], section[15]):
            m = 1 if raw_mips == 0 else raw_mips
            if 1 <= m <= 14:
                candidates.append((w_a, h_a, fmt_map[fmt_b], m))

    fmt_c = section[0]
    w_b, h_b = struct.unpack_from(f"{endian}HH", section, 4)
    raw_mips_b = section[10]
    m_b = 1 if raw_mips_b == 0 else raw_mips_b
    if fmt_c in fmt_map and 4 <= w_b <= 4096 and 4 <= h_b <= 4096 and 1 <= m_b <= 14:
        candidates.append((w_b, h_b, fmt_map[fmt_c], m_b))

    sec_len = len(section)
    for width, height, fmt, mips in candidates:
        mip0_size = _expected_tex_bytes(width, height, fmt)
        if mip0_size <= 0 or mip0_size > sec_len:
            continue

        total_mips = 0
        mw, mh = width, height
        for _ in range(mips):
            total_mips += _expected_tex_bytes(mw, mh, fmt)
            mw = max(1, mw // 2)
            mh = max(1, mh // 2)

        # Verifica tabela de mipmaps padrão em section[16 : 16 + mips*8]
        mip_table_offsets: list[int] = []
        for header_len in (16, 32):
            off_tbl = header_len + mips * 8
            off_tbl_16 = (off_tbl + 15) & ~15
            off_tbl_wide = header_len + mips * 16
            off_tbl_wide_16 = (off_tbl_wide + 15) & ~15
            mip_table_offsets.extend([off_tbl, off_tbl_16, off_tbl_wide, off_tbl_wide_16])

        offsets_to_try = [
            *mip_table_offsets,
            sec_len - total_mips,
            sec_len - mip0_size,
        ]

        max_pad = max(64, mips * 64 + 64)
        for off in dict.fromkeys(offsets_to_try):
            if off < 16 or off + mip0_size > sec_len:
                continue
            rem = sec_len - off
            exact_or_padded = (
                rem == total_mips
                or rem == mip0_size
                or abs(rem - total_mips) <= max_pad
                or (mips == 1 and rem <= mip0_size + max_pad)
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
        if sec_off == 0 or sec_size < 16 or sec_off + sec_size > len(data):
            continue
        chunk = data[sec_off : sec_off + sec_size]
        if sec_type in (0x7A0B60DA, 0x160A3322) or chunk.startswith(b"DDS "):
            decoded = _decode_rx3_texture_section(chunk, endian)
            if decoded is not None:
                textures.append(decoded)
        else:
            decoded = _decode_rx3_texture_section(chunk, endian)
            if decoded is not None:
                textures.append(decoded)
    return textures


def decode_asset_to_pngs(data: bytes) -> list[tuple[int, int, bytes]]:
    """Converte bytes brutos de um asset (`.png`, `.dds`, `.rx3`) para lista de `(w, h, png_bytes)`."""
    if not data:
        return []
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        if len(data) >= 24 and data[12:16] == b"IHDR":
            w, h = struct.unpack_from(">II", data, 16)
            return [(w, h, data)]
        return [(0, 0, data)]
    if data.startswith(b"DDS "):
        dec = decode_dds_to_rgba(data)
        if dec is None:
            return []
        w, h, rgba = dec
        return [(w, h, rgba_to_png(w, h, rgba))]
    if data[:4] in (b"RX3l", b"RX3b"):
        textures = decode_rx3_textures(data)
        return [(w, h, rgba_to_png(w, h, rgba)) for w, h, rgba in textures]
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
                f"data/ui/imgassets/crest/256x256/l{tid}.dds",
                f"data/ui/imgassets/crest/256x256/l{tid}.png",
                f"data/ui/imgassets/crest/light/l{tid}.dds",
                f"data/ui/imgassets/crest/light/l{tid}.png",
                f"data/ui/imgassets/crest/dark/l{tid}.dds",
                f"data/ui/imgassets/crest/dark/l{tid}.png",
                f"data/ui/imgassets/crest/128x128/l{tid}.dds",
                f"data/ui/imgassets/crest50x50/l{tid}.dds",
                f"data/ui/imgassets/crest50x50/light/l{tid}.dds",
                f"data/ui/imgassets/crest50x50/dark/l{tid}.dds",
                f"data/ui/imgassets/crest/50x50/l{tid}.dds",
                f"data/ui/imgassets/crest32x32/l{tid}.dds",
                f"data/ui/imgassets/crest/32x32/l{tid}.dds",
                f"data/ui/imgassets/crest16x16/l{tid}.dds",
                f"data/ui/imgassets/crest/t{tid}.dds",
                f"data/ui/imgassets/crest/m{tid}.dds",
                f"data/ui/imgassets/crest/s{tid}.dds",
                f"data/ui/imgassets/crest/{tid}.dds",
                f"data/ui/imgassets/crest/{tid}.png",
            ]
        )
    locs = index.lookup_all(*candidates)
    for tid in ids:
        for prefix in ("l", "t", ""):
            for ext in ("dds", "png", "rx3"):
                locs.extend(index.lookup_basename_all(f"{prefix}{tid}.{ext}", must_contain=("crest",)))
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
        f"data/ui/imgassets/compobj/l{leagueid}.dds",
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
                f"data/ui/imgassets/heads/2dheads/{pid}.dds",
                f"data/ui/imgassets/heads/2dheads/{pid}.png",
                f"data/ui/imgassets/heads/p{pid}.dds",
                f"data/ui/imgassets/heads/p{pid}.png",
                f"data/ui/imgassets/heads/p{pid}.rx3",
                f"data/ui/imgassets/heads/2d/p{pid}.dds",
                f"data/ui/imgassets/heads/128x128/p{pid}.dds",
                f"data/ui/imgassets/heads/256x256/p{pid}.dds",
                f"data/ui/imgassets/heads/{pid}.dds",
                f"data/ui/imgassets/players/p{pid}.dds",
                f"data/ui/imgassets/players/{pid}.dds",
                f"data/ui/imgassets/playerheads/p{pid}.dds",
                f"data/ui/imgassets/minifaces/p{pid}.dds",
            ]
        )
    locs = index.lookup_all(*candidates)
    for pid in ids:
        for prefix in ("p", ""):
            for ext in ("dds", "png", "rx3"):
                locs.extend(
                    index.lookup_basename_all(
                        f"{prefix}{pid}.{ext}",
                        must_contain=("head", "2dhead", "miniface", "player"),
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
