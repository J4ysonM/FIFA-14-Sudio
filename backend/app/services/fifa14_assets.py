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


class GameAssetIndex:
    """Índice em memória dos assets visuais de uma instalação do FIFA 14."""

    def __init__(self, game_dir: Path) -> None:
        self.game_dir = game_dir
        self.entries: dict[str, AssetLocation] = {}
        self.by_basename: dict[str, list[str]] = {}
        self.bh_entries: dict[int, BhHashEntry] = {}
        self._build()

    def _register(self, loc: AssetLocation) -> None:
        norm = loc.virtual_path
        if norm not in self.entries:
            self.entries[norm] = loc
            base = norm.rsplit("/", 1)[-1]
            self.by_basename.setdefault(base, []).append(norm)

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

        # 2. Arquivos .big (e .bh de fallback caso algum .big não tenha cabeçalho BIGF/BIG4)
        big_files: list[Path] = []
        try:
            # Prioriza patches/DLCs e data3/data0..data7
            candidates = sorted(self.game_dir.glob("*.big"))
            if dlc_dir.is_dir():
                candidates.extend(sorted(dlc_dir.rglob("*.big")))
            # Ordena colocando data3 (UI) / patch / dlc primeiro e depois data0..data7
            def _sort_key(p: Path) -> tuple[int, str]:
                n = p.name.lower()
                if "patch" in str(p).lower():
                    return (0, n)
                if "dlc" in str(p).lower():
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
            parsed_big = self._index_big_archive(big_path)
            if not parsed_big:
                bh_path = big_path.with_suffix(".bh")
                if bh_path.is_file():
                    self._index_bh_archive(bh_path, big_path)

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

                # Padrão EA BIGF/BIG4: magic(4), archive_size_le(4), count_be(4), first_offset_be(4)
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
            if entry_off + entry_size > file_size:
                continue
            vpath = raw_name.strip().lstrip("/\\").lower().replace("\\", "/")
            if not vpath:
                continue
            if not vpath.startswith("data/"):
                # Alguns arquivos dentro de .big já começam com data/, outros com ui/...
                if vpath.startswith(("ui/", "sceneassets/")):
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
        if len(data) < 20:
            return

        # Tenta detectar cabeçalho BIG4/BINF de 16 bytes + registros de 12 bytes
        if data[:4] in (b"BIG4", b"BIGF", b"BINF"):
            count_le = struct.unpack_from("<I", data, 8)[0]
            count_be = struct.unpack_from(">I", data, 8)[0]
            start = 16
            if 0 < count_le <= 400_000 and start + count_le * 12 <= len(data):
                count, endian = count_le, "<"
            elif 0 < count_be <= 400_000 and start + count_be * 12 <= len(data):
                count, endian = count_be, ">"
            else:
                return
        else:
            count_le = struct.unpack_from("<I", data, 0)[0]
            start = 4
            if 0 < count_le <= 400_000 and start + count_le * 12 <= len(data):
                count, endian = count_le, "<"
            else:
                return

        for i in range(count):
            off = start + i * 12
            h, v1, v2 = struct.unpack_from(f"{endian}III", data, off)
            # Detecta se v1 é (offset >> 4) e v2 é size (ou vice-versa)
            if (v1 << 4) + v2 <= big_size and v2 > 0:
                real_off, real_size = (v1 << 4), v2
            elif v1 + v2 <= big_size and v2 > 0:
                real_off, real_size = v1, v2
            elif (v2 << 4) + v1 <= big_size and v1 > 0:
                real_off, real_size = (v2 << 4), v1
            else:
                continue
            self.bh_entries.setdefault(h, BhHashEntry(big_path=big_path, offset=real_off, size=real_size))

    def lookup(self, *candidate_paths: str) -> AssetLocation | None:
        for p in candidate_paths:
            norm = p.strip().lstrip("/\\").lower().replace("\\", "/")
            if norm in self.entries:
                return self.entries[norm]
        if self.bh_entries:
            for p in candidate_paths:
                norm = p.strip().lstrip("/\\").lower().replace("\\", "/")
                for h in (_ea_hash(norm, 0), _ea_hash(norm, 5381)):
                    bh = self.bh_entries.get(h)
                    if bh is not None:
                        return AssetLocation(
                            virtual_path=norm,
                            big_path=bh.big_path,
                            offset=bh.offset,
                            size=bh.size,
                        )
        return None

    def lookup_basename(self, basename: str, must_contain: tuple[str, ...] = ()) -> AssetLocation | None:
        key = basename.lower()
        paths = self.by_basename.get(key)
        if not paths:
            return None
        if not must_contain:
            return self.entries[paths[0]]
        for p in paths:
            if any(part in p for part in must_contain):
                return self.entries[p]
        return None

    def lookup_prefix(self, prefix: str, suffix: str = ".rx3") -> AssetLocation | None:
        norm_prefix = prefix.lower().replace("\\", "/")
        matches = [k for k in self.entries if k.startswith(norm_prefix) and k.endswith(suffix)]
        if not matches:
            return None
        matches.sort()
        return self.entries[matches[0]]


_INDEX_LOCK = threading.Lock()
_INDEX_CACHE: dict[str, GameAssetIndex] = {}


def _ea_hash(path: str, seed: int = 0) -> int:
    h = seed & 0xFFFFFFFF
    for ch in path:
        h = ((h * 33) + ord(ch)) & 0xFFFFFFFF
    return h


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
        if (cand / "data0.big").is_file() or (cand / "data3.big").is_file() or (cand / "data0.bh").is_file():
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


# ---------------------------------------------------------------------------
# Descompressão (RefPack 0x10FB / zlib / ChunkZip)
# ---------------------------------------------------------------------------


def decompress_refpack(data: bytes) -> bytes:
    """Descomprime fluxo EA RefPack (QFS, magic `0x10FB` / `0x90FB`)."""
    if len(data) < 6:
        return data
    b0, b1 = data[0], data[1]
    if b1 != 0xFB or (b0 & 0x3E) != 0x10:
        return data

    pos = 2
    size_bytes = 4 if (b0 & 0x80) else 3
    if b0 & 0x01:
        # Pula tamanho comprimido opcional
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


def maybe_decompress(data: bytes) -> bytes:
    if len(data) < 6:
        return data
    if data[1] == 0xFB and (data[0] & 0x3E) == 0x10:
        return decompress_refpack(data)
    if data[:2] in (b"\x78\x9c", b"\x78\xda", b"\x78\x01"):
        try:
            return zlib.decompress(data)
        except zlib.error:
            return data
    if data[:8] in (b"ChunkZip", b"chunkzip") or data[:4] == b"CHNK":
        # Tenta localizar blocos zlib dentro do wrapper ChunkZip
        idx = data.find(b"\x78\x9c")
        if idx < 0:
            idx = data.find(b"\x78\xda")
        if idx >= 0:
            out = bytearray()
            pos = idx
            while pos < len(data) - 2:
                if data[pos : pos + 2] in (b"\x78\x9c", b"\x78\xda", b"\x78\x01"):
                    try:
                        d = zlib.decompressobj()
                        out.extend(d.decompress(data[pos:]))
                        consumed = len(data[pos:]) - len(d.unused_data)
                        pos += max(2, consumed)
                        continue
                    except zlib.error:
                        break
                nxt = data.find(b"\x78\x9c", pos + 1)
                if nxt < 0:
                    break
                pos = nxt
            if out:
                return bytes(out)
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
# Decodificador DXT1 / DXT3 / DXT5 / BGRA8888 -> PNG puro-Python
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
    if fmt == "BGRA8888":
        need = total * 4
        buf = raw[:need].ljust(need, b"\x00")
        for i in range(0, need, 4):
            out[i] = buf[i + 2]
            out[i + 1] = buf[i + 1]
            out[i + 2] = buf[i]
            out[i + 3] = buf[i + 3]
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
            elif dxgi in (27, 28, 29):
                mode = "RGBA8888"
            elif dxgi in (87, 90, 91):
                mode = "BGRA8888"
    elif rgb_bits == 32:
        mode = "RGBA8888" if (r_mask == 0x000000FF and b_mask == 0x00FF0000) else "BGRA8888"
    elif rgb_bits == 24:
        mode = "RGB888" if r_mask == 0x0000FF else "BGR888"

    if mode is None:
        return None

    pixels = data[payload_offset:]
    if mode in ("DXT1", "DXT3", "DXT5"):
        rgba = _decode_dxt_blocks(pixels, width, height, mode)
    else:
        rgba = _decode_raw_pixels(pixels, width, height, mode)
        if rgb_bits == 32 and a_mask == 0:
            # Sem canal alfa explícito -> força opaco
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
    if fmt in ("BGRA8888", "RGBA8888"):
        return width * height * 4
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
        7: "BGRA8888",
        10: "DXT1",
        11: "DXT5",
        0x15: "BGRA8888",
        0x16: "BGRA8888",
    }

    # Layout padrão EA RX3::Texture:
    # 0x00: size(4), 0x04: fmt(1), 0x05: type(1), 0x06: pad(2),
    # 0x08: width(2), 0x0A: height(2), 0x0C: depth(2 ou 1+mips), 0x0E: mips(1), 0x0F: pad(1)
    # Seguido por tabela de mipmaps (`mips * 8` bytes: pitch + size) e pixels.
    candidates: list[tuple[int, int, str, int]] = []

    fmt_b = section[4]
    w_a, h_a, _d_a = struct.unpack_from(f"{endian}HHH", section, 8)
    if fmt_b in fmt_map and 4 <= w_a <= 4096 and 4 <= h_a <= 4096:
        for mips_a in (section[14], section[13], section[15]):
            if 1 <= mips_a <= 14:
                candidates.append((w_a, h_a, fmt_map[fmt_b], mips_a))

    # Variação alternativa com header onde fmt está em offset 0 e width/height em offset 4
    fmt_c = section[0]
    w_b, h_b = struct.unpack_from(f"{endian}HH", section, 4)
    mips_b = section[10]
    if fmt_c in fmt_map and 4 <= w_b <= 4096 and 4 <= h_b <= 4096 and 1 <= mips_b <= 14:
        candidates.append((w_b, h_b, fmt_map[fmt_c], mips_b))

    for width, height, fmt, mips in candidates:
        mip0_size = _expected_tex_bytes(width, height, fmt)
        if mip0_size <= 0 or mip0_size > len(section):
            continue

        total_mips = 0
        mw, mh = width, height
        for _ in range(mips):
            total_mips += _expected_tex_bytes(mw, mh, fmt)
            mw = max(1, mw // 2)
            mh = max(1, mh // 2)

        # Testa os possíveis inícios do stream de pixels validando com o tamanho total da seção
        offsets_to_try = [
            16 + mips * 8,
            (16 + mips * 8 + 15) & ~15,
            16 + mips * 16,
            (16 + mips * 16 + 15) & ~15,
            len(section) - total_mips,
            len(section) - mip0_size,
        ]
        # Procura também offset alinhado logo após tabela de mips que bata com total_mips
        for off in offsets_to_try:
            if off < 16 or off + mip0_size > len(section):
                continue
            rem = len(section) - off
            if rem == total_mips or rem == mip0_size or abs(rem - total_mips) <= 32:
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
        # `0x7A0B60DA` (e variações) representam seções de imagem no RX3
        chunk = data[sec_off : sec_off + sec_size]
        if sec_type in (0x7A0B60DA, 0x160A3322) or chunk.startswith(b"DDS "):
            decoded = _decode_rx3_texture_section(chunk, endian)
            if decoded is not None:
                textures.append(decoded)
        else:
            # Tenta decodificar apenas se o header for consistente com seção de imagem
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


def _find_club_crest_loc(index: GameAssetIndex, teamid: int, assetid: int | None = None) -> AssetLocation | None:
    ids = [teamid]
    if assetid and assetid != teamid and assetid > 0:
        ids.append(assetid)
    for tid in ids:
        loc = index.lookup(
            f"data/ui/imgassets/crest/l{tid}.dds",
            f"data/ui/imgassets/crest/light/l{tid}.dds",
            f"data/ui/imgassets/crest/dark/l{tid}.dds",
            f"data/ui/imgassets/crest50x50/l{tid}.dds",
            f"data/ui/imgassets/crest32x32/l{tid}.dds",
            f"data/ui/imgassets/crest16x16/l{tid}.dds",
            f"data/ui/imgassets/crest/l{tid}.png",
            f"data/ui/imgassets/crest/l{tid}.rx3",
            f"data/ui/imgassets/crest/t{tid}.dds",
        )
        if loc is not None:
            return loc
        for ext in ("dds", "png", "rx3"):
            bl = index.lookup_basename(f"l{tid}.{ext}", must_contain=("crest",))
            if bl is not None:
                return bl
    return None


def _find_league_logo_loc(index: GameAssetIndex, leagueid: int, slot: str) -> AssetLocation | None:
    if slot == "banner":
        loc = index.lookup(
            f"data/ui/imgassets/leagues/l{leagueid}_banner.dds",
            f"data/ui/imgassets/leagues/b{leagueid}.dds",
            f"data/ui/imgassets/leaguelogos/b{leagueid}.dds",
            f"data/ui/imgassets/leaguebanners/l{leagueid}.dds",
            f"data/ui/imgassets/matchbanner/l{leagueid}.dds",
            f"data/ui/imgassets/leagues/l{leagueid}_banner.png",
        )
        if loc is not None:
            return loc
        for name in (f"b{leagueid}.dds", f"l{leagueid}_banner.dds", f"b{leagueid}.png"):
            bl = index.lookup_basename(name, must_contain=("league", "comp", "banner"))
            if bl is not None:
                return bl
        return None

    loc = index.lookup(
        f"data/ui/imgassets/leagues/l{leagueid}.dds",
        f"data/ui/imgassets/leaguelogos/l{leagueid}.dds",
        f"data/ui/imgassets/compobj/l{leagueid}.dds",
        f"data/ui/imgassets/crest/league/l{leagueid}.dds",
        f"data/ui/imgassets/leagues/l{leagueid}.png",
        f"data/ui/imgassets/leagues/l{leagueid}.rx3",
    )
    if loc is not None:
        return loc
    for ext in ("dds", "png", "rx3"):
        bl = index.lookup_basename(f"l{leagueid}.{ext}", must_contain=("league", "compobj"))
        if bl is not None:
            return bl
    return None


def _find_miniface_loc(index: GameAssetIndex, playerid: int, headassetid: int = 0) -> AssetLocation | None:
    candidates: list[str] = []
    ids = [playerid]
    if headassetid > 0 and headassetid != playerid:
        ids.append(headassetid)
    for pid in ids:
        candidates.extend(
            [
                f"data/ui/imgassets/heads/p{pid}.dds",
                f"data/ui/imgassets/heads/2d/p{pid}.dds",
                f"data/ui/imgassets/players/p{pid}.dds",
                f"data/ui/imgassets/heads/p{pid}.png",
                f"data/ui/imgassets/heads/p{pid}.rx3",
            ]
        )
    loc = index.lookup(*candidates)
    if loc is not None:
        return loc
    for pid in ids:
        for ext in ("dds", "png", "rx3"):
            bl = index.lookup_basename(f"p{pid}.{ext}", must_contain=("heads", "players"))
            if bl is not None:
                return bl
    return None


def _find_kit_loc(
    index: GameAssetIndex,
    teamid: int,
    kit_type: str,
    assetid: int | None = None,
    year: int | None = None,
) -> AssetLocation | None:
    knum = KIT_TYPE_TO_NUM.get(kit_type)
    if knum is None:
        return None
    ids = [teamid]
    if assetid and assetid != teamid and assetid > 0:
        ids.append(assetid)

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
        loc = index.lookup(*cands)
        if loc is not None:
            return loc
        # Qualquer variação `kit_{tid}_{knum}_*.rx3`
        pref = index.lookup_prefix(f"data/sceneassets/kit/kit_{tid}_{knum}_", ".rx3")
        if pref is not None:
            return pref
        bl = index.lookup_basename(f"kit_{tid}_{knum}_0.rx3")
        if bl is not None:
            return bl
    return None


def has_club_crest(conn: sqlite3.Connection, teamid: int, assetid: int | None = None) -> bool:
    idx = get_game_index(conn)
    return idx is not None and _find_club_crest_loc(idx, teamid, assetid) is not None


def has_league_logo(conn: sqlite3.Connection, leagueid: int, slot: str = "main") -> bool:
    idx = get_game_index(conn)
    return idx is not None and _find_league_logo_loc(idx, leagueid, slot) is not None


def has_player_miniface(conn: sqlite3.Connection, playerid: int, headassetid: int = 0) -> bool:
    idx = get_game_index(conn)
    return idx is not None and _find_miniface_loc(idx, playerid, headassetid) is not None


def has_kit_asset(
    conn: sqlite3.Connection,
    teamid: int,
    kit_type: str,
    assetid: int | None = None,
    year: int | None = None,
) -> bool:
    idx = get_game_index(conn)
    return idx is not None and _find_kit_loc(idx, teamid, kit_type, assetid, year) is not None


def _extract_and_cache(
    project_id: str,
    cache_key: str,
    loc: AssetLocation,
    frame: int = 0,
) -> tuple[Path, int, list[dict[str, int]]] | None:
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
                idx = max(0, min(frame, count - 1))
                png_path = (cdir / f"{cache_key}_f{idx}.png").resolve()
                if png_path.is_relative_to(cdir) and png_path.is_file():
                    return png_path, count, frames
        except (OSError, ValueError, TypeError):
            pass

    raw = _read_location_bytes(loc)
    if not raw:
        return None
    pngs = decode_asset_to_pngs(raw)
    if not pngs:
        return None

    frames_meta: list[dict[str, int]] = []
    for i, (w, h, png_bytes) in enumerate(pngs):
        target = (cdir / f"{cache_key}_f{i}.png").resolve()
        if target.is_relative_to(cdir):
            target.write_bytes(png_bytes)
            frames_meta.append({"index": i, "width": w, "height": h})

    if not frames_meta:
        return None
    meta_file.write_text(
        json.dumps({"count": len(frames_meta), "frames": frames_meta}, ensure_ascii=False),
        encoding="utf-8",
    )
    chosen = max(0, min(frame, len(frames_meta) - 1))
    chosen_path = (cdir / f"{cache_key}_f{chosen}.png").resolve()
    if not chosen_path.is_file():
        return None
    return chosen_path, len(frames_meta), frames_meta


def get_club_crest_png(
    conn: sqlite3.Connection,
    project_id: str,
    teamid: int,
    assetid: int | None = None,
) -> Path | None:
    idx = get_game_index(conn)
    if idx is None:
        return None
    loc = _find_club_crest_loc(idx, teamid, assetid)
    if loc is None:
        return None
    res = _extract_and_cache(project_id, f"crest_{teamid}", loc, frame=0)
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
    loc = _find_league_logo_loc(idx, leagueid, slot)
    if loc is None:
        return None
    res = _extract_and_cache(project_id, f"league_{leagueid}_{slot}", loc, frame=0)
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
    loc = _find_miniface_loc(idx, playerid, headassetid)
    if loc is None:
        return None
    res = _extract_and_cache(project_id, f"face_{playerid}", loc, frame=0)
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
    loc = _find_kit_loc(idx, teamid, kit_type, assetid=assetid, year=year)
    if loc is None:
        return None
    return _extract_and_cache(project_id, f"kit_{teamid}_{kit_type}", loc, frame=frame)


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
