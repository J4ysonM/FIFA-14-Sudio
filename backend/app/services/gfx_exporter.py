"""Conversor e exportador de gráficos personalizados para o formato nativo do FIFA 14 (DDS, RX3, BH).

Suporta:
  - Decodificação de imagens enviadas (PNG/JPG/WEBP via Pillow ou PNG puro-Python como fallback).
  - Redimensionamento para dimensões oficiais do FIFA 14 (escudos, logos de liga, rostos 2D, uniformes).
  - Compressão DXT1 / DXT5 + BGRA8888 com geração automática de mipmaps em containers `.dds`.
  - Montagem de containers `.rx3` para kits (clonando template do jogo quando disponível ou gerando RX3l válido).
  - Remoção segura de entradas conflitantes em `.bh` para destravar leitura de arquivos soltos em `Game/data/`.
"""

from __future__ import annotations

import hashlib
import io
import sqlite3
import struct
import zlib
from pathlib import Path
from typing import Any

from backend.app.services import fifa14_assets

try:
    from PIL import Image  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - fallback puro-Python ativo
    Image = None  # type: ignore[assignment]


class GfxExportError(RuntimeError):
    """Erro ao converter ou gravar gráficos personalizados no jogo."""


# ---------------------------------------------------------------------------
# Decodificação de imagem de entrada -> RGBA
# ---------------------------------------------------------------------------


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _decode_png_pure_python(data: bytes) -> tuple[int, int, bytes]:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise GfxExportError("Arquivo não é um PNG válido.")

    pos = 8
    n = len(data)
    width = height = bit_depth = color_type = interlace = 0
    idat_parts: list[bytes] = []
    palette: list[tuple[int, int, int]] = []
    trns_data: bytes = b""

    while pos + 8 <= n:
        length, ctype = struct.unpack_from(">I4s", data, pos)
        pos += 8
        if pos + length + 4 > n:
            break
        payload = data[pos : pos + length]
        pos += length + 4

        if ctype == b"IHDR" and len(payload) >= 13:
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(
                ">IIBBBBB", payload[:13]
            )
        elif ctype == b"PLTE":
            palette = [
                (payload[i], payload[i + 1], payload[i + 2])
                for i in range(0, len(payload) - (len(payload) % 3), 3)
            ]
        elif ctype == b"tRNS":
            trns_data = payload
        elif ctype == b"IDAT":
            idat_parts.append(payload)
        elif ctype == b"IEND":
            break

    if width <= 0 or height <= 0 or not idat_parts:
        raise GfxExportError("PNG incompleto ou corrompido.")
    if interlace != 0:
        raise GfxExportError("PNG entrelaçado requer Pillow instalado para conversão.")
    if bit_depth != 8:
        raise GfxExportError("PNG deve estar em 8 bits por canal (ou instale Pillow).")

    spp_map = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
    spp = spp_map.get(color_type)
    if spp is None:
        raise GfxExportError(f"Tipo de cor PNG não suportado ({color_type}).")

    raw = zlib.decompress(b"".join(idat_parts))
    row_bytes = width * spp
    stride = row_bytes + 1
    if len(raw) < stride * height:
        raise GfxExportError("Dados IDAT insuficientes no PNG.")

    unfiltered = bytearray(row_bytes * height)
    prev_row = bytearray(row_bytes)

    for y in range(height):
        src_off = y * stride
        ftype = raw[src_off]
        cur = bytearray(raw[src_off + 1 : src_off + 1 + row_bytes])
        if ftype == 1:  # Sub
            for i in range(spp, row_bytes):
                cur[i] = (cur[i] + cur[i - spp]) & 0xFF
        elif ftype == 2:  # Up
            for i in range(row_bytes):
                cur[i] = (cur[i] + prev_row[i]) & 0xFF
        elif ftype == 3:  # Average
            for i in range(row_bytes):
                left = cur[i - spp] if i >= spp else 0
                cur[i] = (cur[i] + ((left + prev_row[i]) >> 1)) & 0xFF
        elif ftype == 4:  # Paeth
            for i in range(row_bytes):
                a = cur[i - spp] if i >= spp else 0
                b = prev_row[i]
                c = prev_row[i - spp] if i >= spp else 0
                cur[i] = (cur[i] + _paeth(a, b, c)) & 0xFF

        dst_off = y * row_bytes
        unfiltered[dst_off : dst_off + row_bytes] = cur
        prev_row = cur

    if color_type == 6:
        return width, height, bytes(unfiltered)

    out = bytearray(width * height * 4)
    total = width * height
    if color_type == 2:
        tr_r = tr_g = tr_b = -1
        if len(trns_data) >= 6:
            tr_r, tr_g, tr_b = struct.unpack(">HHH", trns_data[:6])
        for i in range(total):
            r, g, b = unfiltered[i * 3 : i * 3 + 3]
            j = i * 4
            out[j] = r
            out[j + 1] = g
            out[j + 2] = b
            out[j + 3] = 0 if (r == tr_r and g == tr_g and b == tr_b) else 255
    elif color_type == 0:
        tr_v = struct.unpack(">H", trns_data[:2])[0] if len(trns_data) >= 2 else -1
        for i in range(total):
            v = unfiltered[i]
            j = i * 4
            out[j] = v
            out[j + 1] = v
            out[j + 2] = v
            out[j + 3] = 0 if v == tr_v else 255
    elif color_type == 4:
        for i in range(total):
            v, a = unfiltered[i * 2], unfiltered[i * 2 + 1]
            j = i * 4
            out[j] = v
            out[j + 1] = v
            out[j + 2] = v
            out[j + 3] = a
    elif color_type == 3:
        for i in range(total):
            idx = unfiltered[i]
            r, g, b = palette[idx] if idx < len(palette) else (0, 0, 0)
            a = trns_data[idx] if idx < len(trns_data) else 255
            j = i * 4
            out[j] = r
            out[j + 1] = g
            out[j + 2] = b
            out[j + 3] = a
    return width, height, bytes(out)


def load_image_rgba(path: Path) -> tuple[int, int, bytes]:
    """Lê PNG/JPG/WEBP do disco e devolve `(width, height, rgba_bytes)`."""
    if not path.is_file():
        raise GfxExportError(f"Arquivo de imagem não encontrado: {path.name}")
    data = path.read_bytes()
    if Image is not None:
        try:
            with Image.open(io.BytesIO(data)) as img:
                rgba_img = img.convert("RGBA")
                return rgba_img.width, rgba_img.height, rgba_img.tobytes()
        except Exception as exc:
            raise GfxExportError(f"Falha ao abrir imagem '{path.name}': {exc}") from exc

    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return _decode_png_pure_python(data)
    raise GfxExportError(
        f"A imagem '{path.name}' não é PNG e o pacote Pillow não está disponível para converter JPG/WEBP."
    )


def resize_rgba(width: int, height: int, rgba: bytes, target_w: int, target_h: int) -> bytes:
    """Redimensiona buffer RGBA com alta qualidade."""
    if width == target_w and height == target_h:
        return rgba
    if Image is not None:
        resampling = getattr(Image, "Resampling", Image)
        img = Image.frombytes("RGBA", (width, height), rgba)
        resized = img.resize((target_w, target_h), resampling.LANCZOS)
        return resized.tobytes()

    # Fallback puro-Python: downscale 2x rápido ou amostragem bilinear
    if target_w * 2 == width and target_h * 2 == height and width >= 2 and height >= 2:
        out = bytearray(target_w * target_h * 4)
        src_stride = width * 4
        for y in range(target_h):
            sy = y * 2
            row0 = sy * src_stride
            row1 = (sy + 1) * src_stride
            dst_row = y * target_w * 4
            for x in range(target_w):
                sx = x * 8
                dst = dst_row + x * 4
                p00 = row0 + sx
                p01 = p00 + 4
                p10 = row1 + sx
                p11 = p10 + 4
                out[dst] = (rgba[p00] + rgba[p01] + rgba[p10] + rgba[p11]) >> 2
                out[dst + 1] = (rgba[p00 + 1] + rgba[p01 + 1] + rgba[p10 + 1] + rgba[p11 + 1]) >> 2
                out[dst + 2] = (rgba[p00 + 2] + rgba[p01 + 2] + rgba[p10 + 2] + rgba[p11 + 2]) >> 2
                out[dst + 3] = (rgba[p00 + 3] + rgba[p01 + 3] + rgba[p10 + 3] + rgba[p11 + 3]) >> 2
        return bytes(out)

    out = bytearray(target_w * target_h * 4)
    x_ratio = (width - 1) / max(1, target_w - 1) if target_w > 1 else 0.0
    y_ratio = (height - 1) / max(1, target_h - 1) if target_h > 1 else 0.0
    src_stride = width * 4
    for y in range(target_h):
        fy = y * y_ratio
        y0 = int(fy)
        y1 = min(height - 1, y0 + 1)
        wy = fy - y0
        wy_inv = 1.0 - wy
        r0 = y0 * src_stride
        r1 = y1 * src_stride
        dst_row = y * target_w * 4
        for x in range(target_w):
            fx = x * x_ratio
            x0 = int(fx)
            x1 = min(width - 1, x0 + 1)
            wx = fx - x0
            wx_inv = 1.0 - wx

            w00 = wx_inv * wy_inv
            w01 = wx * wy_inv
            w10 = wx_inv * wy
            w11 = wx * wy

            p00 = r0 + x0 * 4
            p01 = r0 + x1 * 4
            p10 = r1 + x0 * 4
            p11 = r1 + x1 * 4
            dst = dst_row + x * 4
            for c in range(4):
                val = (
                    rgba[p00 + c] * w00
                    + rgba[p01 + c] * w01
                    + rgba[p10 + c] * w10
                    + rgba[p11 + c] * w11
                )
                out[dst + c] = max(0, min(255, int(val + 0.5)))
    return bytes(out)


# ---------------------------------------------------------------------------
# Compressor DXT1 / DXT5 / BGRA8888 + DDS + RX3
# ---------------------------------------------------------------------------

_R5 = fifa14_assets._R5
_G6 = fifa14_assets._G6


def _pack_rgb565(r: int, g: int, b: int) -> int:
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


def _unpack_rgb565(c: int) -> tuple[int, int, int]:
    return _R5[(c >> 11) & 0x1F], _G6[(c >> 5) & 0x3F], _R5[c & 0x1F]


def encode_dxt_blocks(rgba: bytes, width: int, height: int, mode: str = "DXT5") -> bytes:
    """Codifica RGBA para blocos DXT1 ou DXT5."""
    bw = max(1, (width + 3) // 4)
    bh = max(1, (height + 3) // 4)
    block_size = 8 if mode == "DXT1" else 16
    out = bytearray(bw * bh * block_size)
    stride = width * 4
    pos = 0

    for by in range(bh):
        py_base = by * 4
        for bx in range(bw):
            px_base = bx * 4
            block_pixels: list[tuple[int, int, int, int]] = []
            for ty in range(4):
                py = min(height - 1, py_base + ty)
                row_off = py * stride
                for tx in range(4):
                    px = min(width - 1, px_base + tx)
                    off = row_off + px * 4
                    block_pixels.append((rgba[off], rgba[off + 1], rgba[off + 2], rgba[off + 3]))

            has_cutout = mode == "DXT1" and any(p[3] < 128 for p in block_pixels)
            color_candidates = (
                [p for p in block_pixels if p[3] >= 128] if has_cutout else block_pixels
            )

            if not color_candidates:
                c0, c1, cbits = 0, 0, 0xFFFFFFFF
            else:
                rs = [p[0] for p in color_candidates]
                gs = [p[1] for p in color_candidates]
                bs = [p[2] for p in color_candidates]
                r_min, r_max = min(rs), max(rs)
                g_min, g_max = min(gs), max(gs)
                b_min, b_max = min(bs), max(bs)
                # Pequena contração reduz desvio de extremos em gradientes
                dr_in = (r_max - r_min) >> 4
                dg_in = (g_max - g_min) >> 4
                db_in = (b_max - b_min) >> 4
                c0 = _pack_rgb565(max(0, r_max - dr_in), max(0, g_max - dg_in), max(0, b_max - db_in))
                c1 = _pack_rgb565(min(255, r_min + dr_in), min(255, g_min + dg_in), min(255, b_min + db_in))

                if has_cutout:
                    if c0 > c1:
                        c0, c1 = c1, c0
                    r0, g0, b0 = _unpack_rgb565(c0)
                    r1, g1, b1 = _unpack_rgb565(c1)
                    pal_rgb = (
                        (r0, g0, b0),
                        (r1, g1, b1),
                        ((r0 + r1) >> 1, (g0 + g1) >> 1, (b0 + b1) >> 1),
                    )
                    cbits = 0
                    for idx, (r, g, b, a) in enumerate(block_pixels):
                        if a < 128:
                            best_i = 3
                        else:
                            best_i = 0
                            best_d = 1 << 30
                            for pi, (pr, pg, pb) in enumerate(pal_rgb):
                                d = (r - pr) * (r - pr) + (g - pg) * (g - pg) + (b - pb) * (b - pb)
                                if d < best_d:
                                    best_d = d
                                    best_i = pi
                        cbits |= best_i << (2 * idx)
                else:
                    if c0 < c1:
                        c0, c1 = c1, c0
                    if c0 == c1:
                        cbits = 0
                    else:
                        r0, g0, b0 = _unpack_rgb565(c0)
                        r1, g1, b1 = _unpack_rgb565(c1)
                        pal_rgb = (
                            (r0, g0, b0),
                            (r1, g1, b1),
                            ((2 * r0 + r1) // 3, (2 * g0 + g1) // 3, (2 * b0 + b1) // 3),
                            ((r0 + 2 * r1) // 3, (g0 + 2 * g1) // 3, (b0 + 2 * b1) // 3),
                        )
                        cbits = 0
                        for idx, (r, g, b, _a) in enumerate(block_pixels):
                            best_i = 0
                            best_d = 1 << 30
                            for pi, (pr, pg, pb) in enumerate(pal_rgb):
                                d = (r - pr) * (r - pr) + (g - pg) * (g - pg) + (b - pb) * (b - pb)
                                if d < best_d:
                                    best_d = d
                                    best_i = pi
                            cbits |= best_i << (2 * idx)

            if mode == "DXT1":
                struct.pack_into("<HHI", out, pos, c0, c1, cbits)
                pos += 8
            else:
                alphas = [p[3] for p in block_pixels]
                a0 = max(alphas)
                a1 = min(alphas)
                if a0 == a1:
                    abits = 0
                else:
                    apal = (
                        a0,
                        a1,
                        (6 * a0 + a1) // 7,
                        (5 * a0 + 2 * a1) // 7,
                        (4 * a0 + 3 * a1) // 7,
                        (3 * a0 + 4 * a1) // 7,
                        (2 * a0 + 5 * a1) // 7,
                        (a0 + 6 * a1) // 7,
                    )
                    abits = 0
                    for idx, alp in enumerate(alphas):
                        best_ai = 0
                        best_ad = 999
                        for api, pa in enumerate(apal):
                            ad = abs(alp - pa)
                            if ad < best_ad:
                                best_ad = ad
                                best_ai = api
                        abits |= best_ai << (3 * idx)
                out[pos] = a0
                out[pos + 1] = a1
                out[pos + 2 : pos + 8] = abits.to_bytes(6, "little")
                struct.pack_into("<HHI", out, pos + 8, c0, c1, cbits)
                pos += 16

    return bytes(out)


def encode_bgra8888(rgba: bytes, width: int, height: int) -> bytes:
    need = width * height * 4
    out = bytearray(need)
    for i in range(0, need, 4):
        out[i] = rgba[i + 2]
        out[i + 1] = rgba[i + 1]
        out[i + 2] = rgba[i]
        out[i + 3] = rgba[i + 3]
    return bytes(out)


def _generate_mip_chain(
    width: int,
    height: int,
    rgba: bytes,
    *,
    mipmaps: bool,
) -> list[tuple[int, int, bytes]]:
    levels: list[tuple[int, int, bytes]] = [(width, height, rgba)]
    if not mipmaps:
        return levels
    mw, mh, cur = width, height, rgba
    while mw > 1 or mh > 1:
        nw = max(1, mw // 2)
        nh = max(1, mh // 2)
        cur = resize_rgba(mw, mh, cur, nw, nh)
        levels.append((nw, nh, cur))
        mw, mh = nw, nh
    return levels


def encode_rgba_to_dds(
    width: int,
    height: int,
    rgba: bytes,
    *,
    fmt: str = "DXT5",
    mipmaps: bool = True,
) -> bytes:
    """Empacota buffer RGBA em um arquivo `.dds` compatível com DirectX 9 / FIFA 14."""
    if fmt == "BGRA8888":
        mip_levels = _generate_mip_chain(width, height, rgba, mipmaps=mipmaps)
        payload = b"".join(encode_bgra8888(buf, mw, mh) for mw, mh, buf in mip_levels)
        pf_flags = 0x41  # DDPF_RGB | DDPF_ALPHAPIXELS
        fourcc = b"\x00\x00\x00\x00"
        rgb_bits = 32
        masks = (0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
        pitch_or_linear = width * 4
        size_flag = 0x8  # DDSD_PITCH
    else:
        use_mode = "DXT1" if fmt == "DXT1" else "DXT5"
        mip_levels = _generate_mip_chain(width, height, rgba, mipmaps=mipmaps)
        payload = b"".join(encode_dxt_blocks(buf, mw, mh, use_mode) for mw, mh, buf in mip_levels)
        pf_flags = 0x4  # DDPF_FOURCC
        fourcc = use_mode.encode("ascii")
        rgb_bits = 0
        masks = (0, 0, 0, 0)
        block_sz = 8 if use_mode == "DXT1" else 16
        pitch_or_linear = max(1, (width + 3) // 4) * max(1, (height + 3) // 4) * block_sz
        size_flag = 0x80000  # DDSD_LINEARSIZE

    flags = 0x1 | 0x2 | 0x4 | 0x1000 | size_flag | (0x20000 if len(mip_levels) > 1 else 0)
    caps = 0x1000 | (0x400008 if len(mip_levels) > 1 else 0)

    header = bytearray(128)
    header[:4] = b"DDS "
    struct.pack_into("<IIIIIII", header, 4, 124, flags, height, width, pitch_or_linear, 0, len(mip_levels))
    struct.pack_into("<II", header, 76, 32, pf_flags)
    header[84:88] = fourcc
    struct.pack_into("<I4I", header, 88, rgb_bits, *masks)
    struct.pack_into("<I", header, 108, caps)
    return bytes(header) + payload


def _build_rx3_texture_section(width: int, height: int, rgba: bytes, fmt: str = "DXT5") -> bytes:
    """Constrói uma seção de textura 2D padrão RX3 (`0x7A0B60DA`) com mipmaps alinhados."""
    use_fmt = "DXT1" if fmt == "DXT1" else "DXT5"
    fmt_code = 0 if use_fmt == "DXT1" else 2
    mip_levels = _generate_mip_chain(width, height, rgba, mipmaps=True)
    mips = len(mip_levels)

    mip_blobs: list[bytes] = []
    mip_table = bytearray()
    for mw, mh, mbuf in mip_levels:
        encoded = encode_dxt_blocks(mbuf, mw, mh, use_fmt)
        mip_blobs.append(encoded)
        mip_table.extend(struct.pack("<II", len(encoded), max(1, (mw + 3) // 4) * (8 if use_fmt == "DXT1" else 16)))

    header_len = 16 + len(mip_table)
    padded_header_len = (header_len + 15) & ~15
    sec_header = bytearray(padded_header_len)
    sec_header[4] = fmt_code
    sec_header[5] = 0x01
    struct.pack_into("<HHH", sec_header, 8, width, height, 1)
    sec_header[14] = mips
    sec_header[16 : 16 + len(mip_table)] = mip_table

    section = sec_header + bytearray(b"".join(mip_blobs))
    struct.pack_into("<I", section, 0, len(section))
    return bytes(section)


def encode_rgba_to_rx3_kit(
    width: int,
    height: int,
    rgba: bytes,
    donor_rx3: bytes | None = None,
) -> bytes:
    """Gera container `RX3l` de uniforme, preservando metadados/calção do template quando existir."""
    if donor_rx3 and len(donor_rx3) >= 32 and donor_rx3[:4] == b"RX3l":
        try:
            unk, _arc_size, count = struct.unpack_from("<III", donor_rx3, 4)
            if 1 <= count <= 128 and 16 + count * 16 <= len(donor_rx3):
                sections: list[tuple[int, bytes, int]] = []
                replaced = False
                pos = 16
                for _ in range(count):
                    sec_type, sec_off, sec_size, pad = struct.unpack_from("<IIII", donor_rx3, pos)
                    pos += 16
                    chunk = (
                        donor_rx3[sec_off : sec_off + sec_size]
                        if (sec_off > 0 and sec_off + sec_size <= len(donor_rx3))
                        else b""
                    )
                    if not replaced and chunk and fifa14_assets._decode_rx3_texture_section(chunk, "<") is not None:
                        fmt = "DXT1" if (len(chunk) > 4 and chunk[4] in (0, 10)) else "DXT5"
                        chunk = _build_rx3_texture_section(width, height, rgba, fmt=fmt)
                        replaced = True
                    sections.append((sec_type, chunk, pad))

                if replaced:
                    dir_end = 16 + len(sections) * 16
                    cur_off = (dir_end + 15) & ~15
                    body = bytearray(b"\x00" * (cur_off - dir_end))
                    new_dir = bytearray()
                    for sec_type, chunk, pad in sections:
                        if not chunk:
                            new_dir.extend(struct.pack("<IIII", sec_type, 0, 0, pad))
                            continue
                        new_dir.extend(struct.pack("<IIII", sec_type, cur_off, len(chunk), pad))
                        body.extend(chunk)
                        cur_off += len(chunk)
                        rem = cur_off % 16
                        if rem:
                            pad_n = 16 - rem
                            body.extend(b"\x00" * pad_n)
                            cur_off += pad_n
                    total_size = 16 + len(new_dir) + len(body)
                    hdr = struct.pack("<4sIII", b"RX3l", unk, total_size, len(sections))
                    return hdr + bytes(new_dir) + bytes(body)
        except struct.error:
            pass

    tex_section = _build_rx3_texture_section(width, height, rgba, fmt="DXT5")
    sec_off = 32
    total_size = sec_off + len(tex_section)
    hdr = struct.pack("<4sIII", b"RX3l", 4, total_size, 1)
    sec_dir = struct.pack("<IIII", 0x7A0B60DA, sec_off, len(tex_section), 0)
    return hdr + sec_dir + tex_section


# ---------------------------------------------------------------------------
# Planejamento e geração dos arquivos gráficos do projeto
# ---------------------------------------------------------------------------


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_gfx_sync_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS gfx_exports (
            asset_key     TEXT PRIMARY KEY,
            source_file   TEXT NOT NULL,
            source_sha256 TEXT NOT NULL,
            exported_at   TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )


def _already_synced(conn: sqlite3.Connection, asset_key: str, src_path: Path) -> tuple[bool, str]:
    try:
        sha = _file_sha256(src_path)
    except OSError:
        return True, ""
    row = conn.execute(
        "SELECT source_sha256 FROM gfx_exports WHERE asset_key = ?", (asset_key,)
    ).fetchone()
    if row is not None and row["source_sha256"] == sha:
        return True, sha
    return False, sha


def _parse_json_obj(raw: Any) -> dict[str, Any]:
    import json

    if isinstance(raw, dict):
        return dict(raw)
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}


def _resolve_donor_kit_rx3(
    index: fifa14_assets.GameAssetIndex | None,
    teamid: int,
    kit_type: str,
    assetid: int | None,
) -> bytes | None:
    if index is None:
        return None
    locs = fifa14_assets._iter_kit_locs(index, teamid, kit_type, assetid)
    for loc in locs:
        raw = fifa14_assets._read_location_bytes(loc)
        if raw and raw[:4] == b"RX3l":
            return raw
    for loc in index.lookup_prefix_all("data/sceneassets/kit/kit_", ".rx3")[:6]:
        raw = fifa14_assets._read_location_bytes(loc)
        if raw and raw[:4] == b"RX3l":
            return raw
    return None


def _pick_kit_vpath(
    index: fifa14_assets.GameAssetIndex | None,
    teamid: int,
    kit_type: str,
    assetid: int | None,
) -> str:
    knum = fifa14_assets.KIT_TYPE_TO_NUM.get(kit_type, 0)
    gid = assetid if (assetid and assetid > 0) else teamid
    if index is not None:
        for loc in fifa14_assets._iter_kit_locs(index, teamid, kit_type, assetid):
            if loc.virtual_path.endswith(".rx3") and "sceneassets/kit/" in loc.virtual_path:
                return loc.virtual_path
    return f"data/sceneassets/kit/kit_{gid}_{knum}_0.rx3"


def collect_pending_gfx_ops(
    conn: sqlite3.Connection,
    project_id: str,
    assets_root: Path | None = None,
) -> list[dict[str, Any]]:
    """Coleta todas as imagens customizadas pendentes de gravação (escudos, logos, kits, rostos)."""
    ensure_gfx_sync_table(conn)
    root = (assets_root or (fifa14_assets.PROJECTS_DIR / f"{project_id}_assets")).resolve()
    if not root.is_dir():
        return []

    index = fifa14_assets.get_game_index(conn)
    ops: list[dict[str, Any]] = []

    # 1. Escudos dos clubes (`team_assets.logo_path`)
    club_rows = conn.execute(
        """
        SELECT ta.teamid, ta.logo_path, t.teamname, t.assetid
        FROM team_assets ta
        JOIN teams t ON t.teamid = ta.teamid
        WHERE ta.logo_path IS NOT NULL
        ORDER BY ta.teamid ASC
        """
    ).fetchall()
    for cr in club_rows:
        tid = int(cr["teamid"])
        aid = int(cr["assetid"]) if cr["assetid"] and int(cr["assetid"]) > 0 else tid
        src = (root / "logos" / Path(str(cr["logo_path"])).name).resolve()
        if not src.is_relative_to(root) or not src.is_file():
            continue
        asset_key = f"club_logo:{tid}"
        synced, sha = _already_synced(conn, asset_key, src)
        if synced:
            continue
        targets = [
            (f"data/ui/imgassets/crest/l{aid}.dds", 256, 256, "DXT5", True),
            (f"data/ui/imgassets/crest50x50/l{aid}.dds", 50, 50, "BGRA8888", False),
            (f"data/ui/imgassets/crest32x32/l{aid}.dds", 32, 32, "DXT5", False),
            (f"data/ui/imgassets/crest16x16/l{aid}.dds", 16, 16, "DXT5", False),
        ]
        if index is not None:
            for extra_sub in ("crest/light", "crest/dark", "crest/50x50"):
                cand = f"data/ui/imgassets/{extra_sub}/l{aid}.dds"
                if index.lookup(cand):
                    dim = 50 if "50x50" in extra_sub else 256
                    fmt = "BGRA8888" if dim == 50 else "DXT5"
                    targets.append((cand, dim, dim, fmt, dim == 256))
        ops.append(
            {
                "kind": "club_logo",
                "preview_type": "escudo_clube",
                "asset_key": asset_key,
                "source_file": str(src),
                "source_sha256": sha,
                "entity_label": f"{cr['teamname']} (ID {tid})",
                "detail": f"Escudo → crest/l{aid}.dds (256×256 + tamanhos menores)",
                "targets": targets,
            }
        )

    # 2. Logos das ligas (`leagues.raw_json -> logo_256_file / logo_banner_file`)
    lg_rows = conn.execute("SELECT leagueid, leaguename, raw_json FROM leagues ORDER BY leagueid ASC").fetchall()
    for lr in lg_rows:
        lid = int(lr["leagueid"])
        lraw = _parse_json_obj(lr["raw_json"])
        for slot, key_name, tw, th, default_vpath in (
            ("main", "logo_256_file", 256, 256, f"data/ui/imgassets/leagues/l{lid}.dds"),
            ("banner", "logo_banner_file", 256, 64, f"data/ui/imgassets/leagues/b{lid}.dds"),
        ):
            fname = lraw.get(key_name)
            if not fname:
                continue
            src = (root / "leagues" / Path(str(fname)).name).resolve()
            if not src.is_relative_to(root) or not src.is_file():
                continue
            asset_key = f"league_logo:{lid}:{slot}"
            synced, sha = _already_synced(conn, asset_key, src)
            if synced:
                continue
            targets = [(default_vpath, tw, th, "DXT5", True)]
            if slot == "banner" and index is not None:
                alt_banner = f"data/ui/imgassets/leagues/l{lid}_banner.dds"
                if index.lookup(alt_banner):
                    targets.append((alt_banner, 256, 64, "DXT5", True))
            ops.append(
                {
                    "kind": "league_logo",
                    "preview_type": "logo_liga",
                    "asset_key": asset_key,
                    "source_file": str(src),
                    "source_sha256": sha,
                    "entity_label": f"{lr['leaguename']} (ID {lid})",
                    "detail": f"Logo ({slot}) → {default_vpath} ({tw}×{th} DXT5)",
                    "targets": targets,
                }
            )

    # 3. Uniformes / Kits (`team_kits.image_path`)
    kit_rows = conn.execute(
        """
        SELECT tk.teamid, tk.kit_type, tk.image_path, t.teamname, t.assetid
        FROM team_kits tk
        JOIN teams t ON t.teamid = tk.teamid
        WHERE tk.image_path IS NOT NULL
        ORDER BY tk.teamid ASC, tk.kit_type ASC
        """
    ).fetchall()
    for kr in kit_rows:
        tid = int(kr["teamid"])
        ktype = str(kr["kit_type"])
        aid = int(kr["assetid"]) if kr["assetid"] and int(kr["assetid"]) > 0 else tid
        src = (root / "kits" / Path(str(kr["image_path"])).name).resolve()
        if not src.is_relative_to(root) or not src.is_file():
            continue
        asset_key = f"kit:{tid}:{ktype}"
        synced, sha = _already_synced(conn, asset_key, src)
        if synced:
            continue
        vpath = _pick_kit_vpath(index, tid, ktype, aid)
        ops.append(
            {
                "kind": "kit",
                "preview_type": "kit_textura",
                "asset_key": asset_key,
                "teamid": tid,
                "assetid": aid,
                "kit_type": ktype,
                "source_file": str(src),
                "source_sha256": sha,
                "entity_label": f"{kr['teamname']} · {ktype.upper()} (ID {tid})",
                "detail": f"Textura .rx3 → {vpath}",
                "targets": [(vpath, 1024, 1024, "RX3", True)],
            }
        )

    # 4. Rostos 2D / Minifaces (`players.raw_json -> face_file`)
    pl_rows = conn.execute(
        """
        SELECT p.playerid, COALESCE(NULLIF(cn.name, ''), fn.name || ' ' || ln.name) AS display_name, p.raw_json
        FROM players p
        LEFT JOIN playernames cn ON cn.nameid = p.commonnameid
        LEFT JOIN playernames fn ON fn.nameid = p.firstnameid
        LEFT JOIN playernames ln ON ln.nameid = p.lastnameid
        WHERE p.raw_json LIKE '%face_file%'
        ORDER BY p.playerid ASC
        """
    ).fetchall()
    for pr in pl_rows:
        pid = int(pr["playerid"])
        praw = _parse_json_obj(pr["raw_json"])
        fname = praw.get("face_file")
        if not fname:
            continue
        src = (root / "faces" / Path(str(fname)).name).resolve()
        if not src.is_relative_to(root) or not src.is_file():
            continue
        asset_key = f"player_face:{pid}"
        synced, sha = _already_synced(conn, asset_key, src)
        if synced:
            continue
        vpath = f"data/ui/imgassets/heads/2dheads/p{pid}.dds"
        ops.append(
            {
                "kind": "player_face",
                "preview_type": "rosto_jogador",
                "asset_key": asset_key,
                "source_file": str(src),
                "source_sha256": sha,
                "entity_label": f"{(pr['display_name'] or f'Jogador {pid}').strip()} (ID {pid})",
                "detail": f"Miniface → {vpath} (256×256 DXT5)",
                "targets": [(vpath, 256, 256, "DXT5", True)],
            }
        )

    return ops


def render_gfx_files(
    conn: sqlite3.Connection,
    ops: list[dict[str, Any]],
) -> list[tuple[str, bytes]]:
    """Converte todas as imagens pendentes para pares `(virtual_path, binary_bytes)`."""
    if not ops:
        return []
    index = fifa14_assets.get_game_index(conn)
    rendered: list[tuple[str, bytes]] = []
    # Deduplica caso dois registros apontem ao mesmo virtual_path
    by_vpath: dict[str, bytes] = {}

    for op in ops:
        src_path = Path(op["source_file"])
        sw, sh, srgba = load_image_rgba(src_path)

        for vpath, tw, th, fmt, mips in op["targets"]:
            if fmt == "RX3":
                # Kits: usa 1024x1024 quando imagem >= 768px, caso contrário 512x512
                dim = 1024 if max(sw, sh) >= 768 else 512
                k_rgba = resize_rgba(sw, sh, srgba, dim, dim)
                donor = _resolve_donor_kit_rx3(
                    index,
                    int(op.get("teamid") or 0),
                    str(op.get("kit_type") or "home"),
                    op.get("assetid"),
                )
                blob = encode_rgba_to_rx3_kit(dim, dim, k_rgba, donor_rx3=donor)
            else:
                # Rosto 2D usa 256x256 se origem >= 200px, senão 128x128 para preservar nitidez
                if op["kind"] == "player_face":
                    fdim = 256 if max(sw, sh) >= 200 else 128
                    tw_use, th_use = fdim, fdim
                else:
                    tw_use, th_use = tw, th
                d_rgba = resize_rgba(sw, sh, srgba, tw_use, th_use)
                blob = encode_rgba_to_dds(tw_use, th_use, d_rgba, fmt=fmt, mipmaps=mips)

            by_vpath[vpath] = blob

    for vpath, blob in by_vpath.items():
        rendered.append((vpath, blob))
    return rendered


# ---------------------------------------------------------------------------
# Remoção segura de hashes conflitantes nos arquivos `.bh`
# ---------------------------------------------------------------------------


def _scan_bh_files(game_dir: Path) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for base in (game_dir, game_dir / "data"):
        if base.is_dir():
            for p in sorted(base.glob("*.bh")):
                rp = p.resolve()
                if rp not in seen:
                    seen.add(rp)
                    found.append(rp)
    dlc_dir = game_dir / "dlc"
    if dlc_dir.is_dir():
        for p in sorted(dlc_dir.rglob("*.bh")):
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append(rp)
    return found


def strip_conflicting_bh_entries(
    bh_bytes: bytes,
    vpaths: list[str],
) -> tuple[bytes, int]:
    """Remove registros do índice `.bh` cujos hashes conflitam com arquivos soltos em `data/`."""
    if len(bh_bytes) < 16 or not vpaths:
        return bh_bytes, 0

    target_hashes: set[int] = set()
    for vp in vpaths:
        norm = vp.strip().lstrip("/\\").lower().replace("\\", "/")
        target_hashes.update(fifa14_assets._candidate_ea_hashes(norm))

    if bh_bytes[:4] in (b"BIG4", b"BIGF", b"BINF"):
        start = 16
        count_le = struct.unpack_from("<I", bh_bytes, 8)[0]
        count_be = struct.unpack_from(">I", bh_bytes, 8)[0]
        if start + count_le * 12 == len(bh_bytes):
            count, endian, count_off = count_le, "<", 8
        elif start + count_be * 12 == len(bh_bytes):
            count, endian, count_off = count_be, ">", 8
        else:
            return bh_bytes, 0
    else:
        start = 4
        count_le = struct.unpack_from("<I", bh_bytes, 0)[0]
        count_be = struct.unpack_from(">I", bh_bytes, 0)[0]
        if start + count_le * 12 == len(bh_bytes):
            count, endian, count_off = count_le, "<", 0
        elif start + count_be * 12 == len(bh_bytes):
            count, endian, count_off = count_be, ">", 0
        else:
            return bh_bytes, 0

    kept = bytearray(bh_bytes[:start])
    removed = 0
    for i in range(count):
        off = start + i * 12
        rec = bh_bytes[off : off + 12]
        h = struct.unpack_from(f"{endian}I", rec, 0)[0]
        if h in target_hashes:
            removed += 1
        else:
            kept.extend(rec)

    if removed == 0:
        return bh_bytes, 0

    struct.pack_into(f"{endian}I", kept, count_off, count - removed)
    return bytes(kept), removed


def mark_gfx_exported(conn: sqlite3.Connection, ops: list[dict[str, Any]]) -> None:
    if not ops:
        return
    ensure_gfx_sync_table(conn)
    for op in ops:
        conn.execute(
            """
            INSERT INTO gfx_exports (asset_key, source_file, source_sha256, exported_at)
            VALUES (?, ?, ?, datetime('now'))
            ON CONFLICT(asset_key) DO UPDATE SET
                source_file = excluded.source_file,
                source_sha256 = excluded.source_sha256,
                exported_at = datetime('now')
            """,
            (op["asset_key"], op["source_file"], op["source_sha256"]),
        )
