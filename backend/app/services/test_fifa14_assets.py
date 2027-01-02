"""Testes unitários para o extrator e decodificador de assets do FIFA 14."""

from __future__ import annotations

import sqlite3
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from backend.app.services import fifa14_assets


def _make_dds_dxt1(width: int = 4, height: int = 4) -> bytes:
    header = bytearray(128)
    header[:4] = b"DDS "
    struct.pack_into("<II", header, 4, 124, 0x1007)
    struct.pack_into("<II", header, 12, height, width)
    struct.pack_into("<I", header, 76, 32)
    struct.pack_into("<I", header, 80, 0x4)  # DDPF_FOURCC
    header[84:88] = b"DXT1"
    # Um bloco 4x4 sólido (c0=0xF800 vermelho, c1=0x001F azul, cbits=0)
    block = struct.pack("<HHI", 0xF800, 0x001F, 0)
    return bytes(header) + block


def _make_dds_bgra32(width: int, height: int, pf_flags: int = 0x41, fourcc: bytes = b"\x00\x00\x00\x00") -> bytes:
    header = bytearray(128)
    header[:4] = b"DDS "
    struct.pack_into("<II", header, 4, 124, 0x1007)
    struct.pack_into("<II", header, 12, height, width)
    struct.pack_into("<I", header, 76, 32)
    struct.pack_into("<I", header, 80, pf_flags)
    header[84:88] = fourcc
    struct.pack_into("<I4I", header, 88, 32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
    pixels = bytes([0x11, 0x22, 0x33, 0xFF]) * (width * height)
    return bytes(header) + pixels


def _make_dds_a4r4g4b4(width: int = 2, height: int = 2) -> bytes:
    header = bytearray(128)
    header[:4] = b"DDS "
    struct.pack_into("<II", header, 4, 124, 0x1007)
    struct.pack_into("<II", header, 12, height, width)
    struct.pack_into("<I", header, 76, 32)
    struct.pack_into("<I", header, 80, 0x41)
    struct.pack_into("<I4I", header, 88, 16, 0x0F00, 0x00F0, 0x000F, 0xF000)
    # A=0xF, R=0xF, G=0x0, B=0x0 => 0xFF00 (little endian)
    pixels = struct.pack("<H", 0xFF00) * (width * height)
    return bytes(header) + pixels


def _make_rx3_texture(width: int = 8, height: int = 8, mips: int = 4, extra_pad: int = 96) -> bytes:
    # Construção de uma seção RX3::Texture com mips + padding extra > 32 bytes
    total_mips = 0
    mw, mh = width, height
    for _ in range(max(1, mips)):
        total_mips += fifa14_assets._expected_tex_bytes(mw, mh, "DXT5")
        mw = max(1, mw // 2)
        mh = max(1, mh // 2)

    tbl_len = max(1, mips) * 8
    sec_header = bytearray(16 + tbl_len)
    sec_header[4] = 2  # DXT5
    struct.pack_into("<HHH", sec_header, 8, width, height, 1)
    sec_header[14] = mips
    pixel_bytes = b"\x00" * (total_mips + extra_pad)
    section = bytes(sec_header) + pixel_bytes
    struct.pack_into("<I", bytearray(section), 0, len(section))

    sec_off = 32
    rx3_hdr = struct.pack("<4sIII", b"RX3l", 0, sec_off + len(section), 1)
    sec_dir = struct.pack("<IIII", 0x7A0B60DA, sec_off, len(section), 0)
    return rx3_hdr + sec_dir + section


def _make_big_and_bh(
    game_dir: Path,
    toc_entries: list[tuple[str, bytes]],
    bh_extra_entries: list[tuple[str, bytes]],
    *,
    shift_bh: bool = False,
    hash_seed: int = 5381,
    strip_data_prefix_in_bh: bool = False,
    pad_big_to: int = 0,
) -> None:
    """Cria par data3.big + data3.bh onde o .bh coexiste com TOC BIGF e contém entradas em offset baixo."""
    toc_blob = bytearray()
    # Primeiro monta offsets após header+TOC estimando tamanho do TOC
    toc_size_est = sum(8 + len(name.encode("latin1")) + 1 for name, _b in toc_entries)
    first_off = 16 + toc_size_est
    first_off = (first_off + 15) & ~15

    payload = bytearray(b"\x00" * first_off)
    # Preenche TOC do BIGF
    for name, content in toc_entries:
        off = len(payload)
        payload.extend(content)
        while len(payload) % 16:
            payload.append(0)
        toc_blob.extend(struct.pack(">II", off, len(content)))
        toc_blob.extend(name.encode("latin1") + b"\x00")

    bh_records: list[tuple[int, int, int]] = []
    # Entradas .bh extras (simulando i68 Regenerator / CM14) ficam logo após as entradas do TOC,
    # bem no início de um arquivo grande (ex. dentro de 1/16 do tamanho total)
    for name, content in bh_extra_entries:
        off = len(payload)
        payload.extend(content)
        while len(payload) % 16:
            payload.append(0)
        hash_name = name[5:] if (strip_data_prefix_in_bh and name.startswith("data/")) else name
        h = fifa14_assets._ea_hash(hash_name, seed=hash_seed, use_xor=False)
        stored_off = (off >> 4) if shift_bh else off
        bh_records.append((h, stored_off, len(content)))

    if pad_big_to > len(payload):
        payload.extend(b"\x00" * (pad_big_to - len(payload)))

    struct.pack_into("<4sI", payload, 0, b"BIGF", len(payload))
    struct.pack_into(">II", payload, 8, len(toc_entries), first_off)
    payload[16 : 16 + len(toc_blob)] = toc_blob
    (game_dir / "data3.big").write_bytes(bytes(payload))

    bh = bytearray(struct.pack("<4sIII", b"BIG4", 0, len(bh_records), 0))
    for h, off_val, sz in bh_records:
        bh.extend(struct.pack("<III", h, off_val, sz))
    (game_dir / "data3.bh").write_bytes(bytes(bh))


class Fifa14AssetsTests(unittest.TestCase):
    def setUp(self) -> None:
        fifa14_assets.invalidate_game_index_cache()

    def tearDown(self) -> None:
        fifa14_assets.invalidate_game_index_cache()

    def _open_conn(self, game_dir: Path) -> sqlite3.Connection:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE project_meta (id INTEGER PRIMARY KEY, fifa_install_path TEXT, source_db_path TEXT)"
        )
        conn.execute(
            "INSERT INTO project_meta (id, fifa_install_path, source_db_path) VALUES (1, ?, ?)",
            (str(game_dir), str(game_dir / "data" / "db" / "fifa_ng_db.db")),
        )
        return conn

    def test_bh_raw_offset_and_coexistence_with_big_toc_and_2dheads_miniface(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game_dir = root / "Game"
            game_dir.mkdir()
            orig_projects_dir = fifa14_assets.PROJECTS_DIR
            fifa14_assets.PROJECTS_DIR = root / "projects"
            try:
                dds_club = _make_dds_dxt1(4, 4)
                dds_messi = zlib.compress(_make_dds_a4r4g4b4(2, 2))
                # Arquivo grande (2MB) com entrada .bh raw offset no início (< 1/16 do arquivo),
                # que antes era corrompida por `(v1 << 4) + v2 <= big_size`.
                _make_big_and_bh(
                    game_dir,
                    toc_entries=[
                        # Entrada quebrada no TOC do .big para testar fallback para .bh e outros caminhos
                        ("data/ui/imgassets/crest/l241.dds", b"GARBAGE_STUB_DATA"),
                    ],
                    bh_extra_entries=[
                        ("data/ui/imgassets/crest/l241.dds", dds_club),
                        ("data/ui/imgassets/heads/2dheads/p158023.dds", dds_messi),
                    ],
                    shift_bh=False,
                    strip_data_prefix_in_bh=True,
                    pad_big_to=2 * 1024 * 1024,
                )

                conn = self._open_conn(game_dir)
                self.assertTrue(fifa14_assets.has_club_crest(conn, 241, project_id="proj_test"))
                crest_png = fifa14_assets.get_club_crest_png(conn, "proj_test", 241)
                self.assertIsNotNone(crest_png)
                self.assertTrue(crest_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

                # Miniface do Messi em 2dheads/p158023.dds indexada via data3.bh sem prefixo data/
                self.assertTrue(fifa14_assets.has_player_miniface(conn, 158023, project_id="proj_test"))
                face_png = fifa14_assets.get_player_miniface_png(conn, "proj_test", 158023)
                self.assertIsNotNone(face_png)
                self.assertTrue(face_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
            finally:
                fifa14_assets.PROJECTS_DIR = orig_projects_dir

    def test_bh_shifted_offset_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game_dir = root / "Game"
            game_dir.mkdir()
            orig_projects_dir = fifa14_assets.PROJECTS_DIR
            fifa14_assets.PROJECTS_DIR = root / "projects"
            try:
                _make_big_and_bh(
                    game_dir,
                    toc_entries=[("data/ui/imgassets/crest/l1.dds", _make_dds_dxt1())],
                    bh_extra_entries=[("data/ui/imgassets/crest/l47.dds", _make_dds_bgra32(4, 4))],
                    shift_bh=True,
                    pad_big_to=128 * 1024,
                )
                conn = self._open_conn(game_dir)
                self.assertTrue(fifa14_assets.has_club_crest(conn, 47, project_id="proj_shift"))
                png = fifa14_assets.get_club_crest_png(conn, "proj_shift", 47)
                self.assertIsNotNone(png)
                self.assertTrue(png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
            finally:
                fifa14_assets.PROJECTS_DIR = orig_projects_dir

    def test_dds_fourcc_with_rgb_and_16bit_and_padded_rx3_and_invalid_stub(self) -> None:
        # DDS com DDPF_FOURCC + DDPF_RGB + DDPF_ALPHAPIXELS (0x45) e fourcc=D3DFMT_A8R8G8B8 (21)
        dds_d3d = _make_dds_bgra32(4, 4, pf_flags=0x45, fourcc=struct.pack("<I", 21))
        dec = fifa14_assets.decode_dds_to_rgba(dds_d3d)
        self.assertIsNotNone(dec)
        self.assertEqual(dec[:2], (4, 4))
        self.assertEqual(dec[2][:4], bytes([0x33, 0x22, 0x11, 0xFF]))

        # RX3 com 4 mips + 96 bytes de padding extra
        rx3_bytes = _make_rx3_texture(8, 8, mips=4, extra_pad=96)
        pngs = fifa14_assets.decode_asset_to_pngs(rx3_bytes)
        self.assertEqual(len(pngs), 1)
        self.assertEqual(pngs[0][:2], (8, 8))

        # Stub corrompido não deve ser reportado como has_club_crest=True
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game_dir = root / "Game"
            loose = game_dir / "data" / "ui" / "imgassets" / "crest"
            loose.mkdir(parents=True)
            (loose / "l999.dds").write_bytes(b"NOT_A_VALID_DDS_IMAGE_AT_ALL")
            conn = self._open_conn(game_dir)
            self.assertFalse(fifa14_assets.has_club_crest(conn, 999))

    def test_zlib_0x785e_and_chunkref_multi_chunk_and_padded_single_mip_rx3(self) -> None:
        dds = _make_dds_dxt1(4, 4)
        # zlib level=1 gera cabeçalho 0x78 0x01 ou 0x78 0x5E; forçamos 0x78 0x5E via compressobj
        comp = zlib.compressobj(level=4)
        z5e = comp.compress(dds) + comp.flush()
        self.assertEqual(z5e[:2], b"\x78\x5e")
        # Com prefixo EA de 8 bytes antes do stream 0x78 0x5E
        wrapped_5e = struct.pack("<II", len(dds), len(z5e)) + z5e
        self.assertEqual(fifa14_assets.maybe_decompress(wrapped_5e), dds)

        # ChunkZip com stream zlib 0x78 0x5E dividido em 2 chunks
        half = len(dds) // 2
        c1 = zlib.compressobj(level=4)
        zc1 = c1.compress(dds[:half]) + c1.flush()
        c2 = zlib.compressobj(level=4)
        zc2 = c2.compress(dds[half:]) + c2.flush()
        chunkzip = b"ChunkZip" + struct.pack("<II", 2, len(dds)) + zc1 + zc2
        self.assertEqual(fifa14_assets.maybe_decompress(chunkzip), dds)

        # RX3 com 1 mip e 256 bytes de padding extra
        rx3_single = _make_rx3_texture(8, 8, mips=1, extra_pad=256)
        pngs = fifa14_assets.decode_asset_to_pngs(rx3_single)
        self.assertEqual(len(pngs), 1)
        self.assertEqual(pngs[0][:2], (8, 8))

    def test_bh_mixed_case_backslash_sdbm_16byte_stride_and_recursive_data_big(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game_dir = root / "Game"
            data_sub = game_dir / "data" / "sub"
            db_dir = game_dir / "data" / "db"
            data_sub.mkdir(parents=True)
            db_dir.mkdir(parents=True)
            orig_projects_dir = fifa14_assets.PROJECTS_DIR
            fifa14_assets.PROJECTS_DIR = root / "projects"
            try:
                dds_arg = _make_dds_dxt1(4, 4)
                dds_messi = _make_dds_a4r4g4b4(2, 2)
                comp_messi = zlib.compressobj(level=4)
                z5e_messi = comp_messi.compress(dds_messi) + comp_messi.flush()

                # Constrói big sem TOC BIGF, apenas via .bh de 16 bytes por registro (offset, size, hash) + SDBM + mixed-case backslash
                payload = bytearray(b"\x00" * 64)
                off_arg = len(payload)
                payload.extend(dds_arg)
                while len(payload) % 16:
                    payload.append(0)
                off_messi = len(payload)
                payload.extend(z5e_messi)
                while len(payload) % 16:
                    payload.append(0)

                struct.pack_into("<4sI", payload, 0, b"BIGF", len(payload))
                struct.pack_into(">II", payload, 8, 0, 64)
                big_path = data_sub / "extra.big"
                big_path.write_bytes(bytes(payload))

                h_arg = fifa14_assets._sdbm_hash(r"data\ui\imgAssets\crest\l1369.dds", 0)
                h_messi = fifa14_assets._fnv1a_hash(r"data\ui\imgAssets\heads\2dHeads\p158023.dds")
                bh = bytearray(struct.pack("<4sIII", b"BIG4", 0, 2, 0))
                bh.extend(struct.pack("<IIII", off_arg, len(dds_arg), h_arg, 0))
                bh.extend(struct.pack("<IIII", off_messi, len(z5e_messi), h_messi, 0))
                (data_sub / "extra.bh").write_bytes(bytes(bh))

                # Mesmo se fifa_install_path apontar para Game/data e houver um .big em Game/data/, find_game_dir deve escolher Game/
                (game_dir / "data" / "dummy.big").write_bytes(b"BIGF" + b"\x00" * 28)
                conn = sqlite3.connect(":memory:")
                conn.row_factory = sqlite3.Row
                conn.execute(
                    "CREATE TABLE project_meta (id INTEGER PRIMARY KEY, fifa_install_path TEXT, source_db_path TEXT)"
                )
                conn.execute(
                    "INSERT INTO project_meta (id, fifa_install_path, source_db_path) VALUES (1, ?, ?)",
                    (str(game_dir / "data"), str(db_dir / "fifa_ng_db.db")),
                )

                self.assertEqual(fifa14_assets.find_game_dir(conn), game_dir)
                self.assertTrue(fifa14_assets.has_club_crest(conn, 1369, project_id="proj_ext"))
                self.assertTrue(fifa14_assets.has_player_miniface(conn, 158023, project_id="proj_ext"))

                diag = fifa14_assets.diagnose_project_assets(conn, teamid=1369, playerid=158023)
                self.assertTrue(diag["found"])
                self.assertTrue(diag["probes"]["club_1369"]["decoded_ok"])
                self.assertTrue(diag["probes"]["player_158023"]["decoded_ok"])
            finally:
                fifa14_assets.PROJECTS_DIR = orig_projects_dir

    def test_sceneassets_faces_and_zdata_archives_and_cache_invalidation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game_dir = root / "Game"
            faces_dir = game_dir / "data" / "sceneassets" / "faces"
            faces_dir.mkdir(parents=True)
            orig_projects_dir = fifa14_assets.PROJECTS_DIR
            fifa14_assets.PROJECTS_DIR = root / "projects"
            try:
                # 1. Minifaces soltas em data/sceneassets/faces/ (.rx3 por prefixo e .dds)
                (faces_dir / "face_20801_0_0_0_0_0_0_0_0_textures.rx3").write_bytes(
                    _make_rx3_texture(8, 8, mips=2, extra_pad=32)
                )
                (faces_dir / "p99901.dds").write_bytes(_make_dds_dxt1(4, 4))

                # 2. Arquivo .zdata compactado com zlib contendo BIGF TOC com caminho sem prefixo data/
                dds_messi = _make_dds_a4r4g4b4(2, 2)
                rx3_neymar = _make_rx3_texture(8, 8, mips=1, extra_pad=16)
                toc_entries = [
                    ("sceneassets/faces/p158023.dds", dds_messi),
                    ("faces/p190871.rx3", rx3_neymar),
                ]
                toc_size_est = sum(8 + len(n.encode("latin1")) + 1 for n, _ in toc_entries)
                first_off = (16 + toc_size_est + 15) & ~15
                arc = bytearray(b"\x00" * first_off)
                toc_blob = bytearray()
                for name, content in toc_entries:
                    off = len(arc)
                    arc.extend(content)
                    while len(arc) % 16:
                        arc.append(0)
                    toc_blob.extend(struct.pack(">II", off, len(content)))
                    toc_blob.extend(name.encode("latin1") + b"\x00")
                struct.pack_into("<4sI", arc, 0, b"BIGF", len(arc))
                struct.pack_into(">II", arc, 8, len(toc_entries), first_off)
                arc[16 : 16 + len(toc_blob)] = toc_blob
                (game_dir / "data" / "faces_pack.zdata").write_bytes(zlib.compress(bytes(arc)))

                # 3. Arquivo .zdata + .zdata.bh usando hash de data/sceneassets/faces/
                dds_head_custom = _make_dds_bgra32(4, 4)
                z_payload = bytearray(b"\x00" * 64)
                off_custom = len(z_payload)
                z_payload.extend(dds_head_custom)
                struct.pack_into("<4sI", z_payload, 0, b"BIGF", len(z_payload))
                struct.pack_into(">II", z_payload, 8, 0, 64)
                z_path = game_dir / "zdata_01.zdata"
                z_path.write_bytes(bytes(z_payload))

                h_custom = fifa14_assets._ea_hash("data/sceneassets/faces/p55555.dds", seed=5381, use_xor=False)
                bh = bytearray(struct.pack("<4sIII", b"BIG4", 0, 1, 0))
                bh.extend(struct.pack("<III", h_custom, off_custom, len(dds_head_custom)))
                (game_dir / "zdata_01.zdata.bh").write_bytes(bytes(bh))

                conn = self._open_conn(game_dir)

                # Verifica todos os casos de miniface
                self.assertTrue(fifa14_assets.has_player_miniface(conn, 20801, project_id="proj_z"))
                self.assertTrue(fifa14_assets.has_player_miniface(conn, 99901, project_id="proj_z"))
                self.assertTrue(fifa14_assets.has_player_miniface(conn, 158023, project_id="proj_z"))
                self.assertTrue(fifa14_assets.has_player_miniface(conn, 190871, project_id="proj_z"))

                # Testa cache de miss seguido de atualização de headassetid + invalidate_player_miniface_cache
                self.assertFalse(fifa14_assets.has_player_miniface(conn, 77777, headassetid=0, project_id="proj_z"))
                fifa14_assets.invalidate_player_miniface_cache("proj_z", 77777)
                self.assertTrue(fifa14_assets.has_player_miniface(conn, 77777, headassetid=55555, project_id="proj_z"))
                face_png = fifa14_assets.get_player_miniface_png(conn, "proj_z", 77777, headassetid=55555)
                self.assertIsNotNone(face_png)
                self.assertTrue(face_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
            finally:
                fifa14_assets.PROJECTS_DIR = orig_projects_dir


if __name__ == "__main__":
    unittest.main()
