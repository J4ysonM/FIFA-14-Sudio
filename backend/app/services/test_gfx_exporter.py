"""Testes unitários para gravação de imagens personalizadas (escudos, kits, logos, rostos) e rollback .bh."""

from __future__ import annotations

import json
import struct
import tempfile
import unittest
from pathlib import Path

from backend.app.core.safety import restore_backup
from backend.app.db.init_db import get_connection, init_project_db
from backend.app.services import fifa14_assets
from backend.app.services.clubs_service import (
    ensure_club_tables,
    set_club_logo,
    set_kit_image,
    set_league_logo,
)
from backend.app.services.gfx_exporter import (
    encode_rgba_to_dds,
    encode_rgba_to_rx3_kit,
    load_image_rgba,
    strip_conflicting_bh_entries,
)
from backend.app.services.patcher import (
    apply_patch_to_game,
    build_patch_plan,
    export_patch_copy,
)
from backend.app.services.test_fifa14_assets import _make_big_and_bh, _make_dds_dxt1, _make_rx3_texture


def _make_solid_png(width: int, height: int, rgba_tuple: tuple[int, int, int, int]) -> bytes:
    buf = bytes(rgba_tuple) * (width * height)
    return fifa14_assets.rgba_to_png(width, height, buf)


class TestGfxExporter(unittest.TestCase):
    def setUp(self) -> None:
        fifa14_assets.invalidate_game_index_cache()

    def tearDown(self) -> None:
        fifa14_assets.invalidate_game_index_cache()

    def test_dds_dxt5_dxt1_bgra_roundtrip(self) -> None:
        rgba = bytes([220, 40, 20, 180]) * (16 * 16)
        for fmt, mips in (("DXT5", True), ("DXT1", True), ("BGRA8888", False)):
            dds = encode_rgba_to_dds(16, 16, rgba, fmt=fmt, mipmaps=mips)
            dec = fifa14_assets.decode_dds_to_rgba(dds)
            self.assertIsNotNone(dec, f"Falhou ao decodificar {fmt}")
            dw, dh, drgba = dec  # type: ignore[misc]
            self.assertEqual((dw, dh), (16, 16))
            self.assertEqual(len(drgba), 16 * 16 * 4)
            # Verifica cor vermelha dominante e alfa coerente
            self.assertGreater(drgba[0], 190)
            self.assertLess(drgba[1], 70)
            if fmt == "DXT5":
                self.assertGreater(drgba[3], 150)
                self.assertLess(drgba[3], 210)

    def test_rx3_kit_donor_preserves_second_texture_and_replaces_first(self) -> None:
        # Monta um RX3 doador com 2 seções de textura (camisa 8x8 + calção 4x4)
        tex0_raw = _make_rx3_texture(8, 8, mips=2, extra_pad=0)
        tex1_raw = _make_rx3_texture(4, 4, mips=1, extra_pad=0)
        _t0, off0, sz0, _p0 = struct.unpack_from("<IIII", tex0_raw, 16)
        _t1, off1, sz1, _p1 = struct.unpack_from("<IIII", tex1_raw, 16)
        sec0 = tex0_raw[off0 : off0 + sz0]
        sec1 = tex1_raw[off1 : off1 + sz1]

        dir_end = 16 + 2 * 16
        off_a = dir_end
        off_b = (off_a + len(sec0) + 15) & ~15
        pad_ab = b"\x00" * (off_b - (off_a + len(sec0)))
        donor = (
            struct.pack("<4sIII", b"RX3l", 4, off_b + len(sec1), 2)
            + struct.pack("<IIII", 0x7A0B60DA, off_a, len(sec0), 0)
            + struct.pack("<IIII", 0x7A0B60DA, off_b, len(sec1), 0)
            + sec0
            + pad_ab
            + sec1
        )

        new_kit_rgba = bytes([10, 180, 90, 255]) * (16 * 16)
        out_rx3 = encode_rgba_to_rx3_kit(16, 16, new_kit_rgba, donor_rx3=donor)
        decoded = fifa14_assets.decode_rx3_textures(out_rx3)
        self.assertEqual(len(decoded), 2)
        self.assertEqual(decoded[0][:2], (16, 16))
        self.assertEqual(decoded[1][:2], (4, 4))
        # Verde dominante no kit atualizado
        self.assertGreater(decoded[0][2][1], 150)

    def test_bh_strip_conflicting_entries_preserves_header_and_unrelated(self) -> None:
        h_crest = fifa14_assets._ea_hash("ui/imgassets/crest/l241.dds", seed=5381, use_xor=False)
        h_keep = fifa14_assets._ea_hash("data/ui/other/keep.dds", seed=5381, use_xor=False)
        bh = bytearray(struct.pack("<4sIII", b"BIG4", 0, 2, 0))
        bh.extend(struct.pack("<III", h_crest, 100, 500))
        bh.extend(struct.pack("<III", h_keep, 700, 300))

        new_bh, removed = strip_conflicting_bh_entries(bytes(bh), ["data/ui/imgassets/crest/l241.dds"])
        self.assertEqual(removed, 1)
        self.assertEqual(len(new_bh), 16 + 12)
        self.assertEqual(struct.unpack_from("<I", new_bh, 8)[0], 1)
        self.assertEqual(struct.unpack_from("<I", new_bh, 16)[0], h_keep)

    def test_full_apply_export_incremental_and_rollback_graphics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game_dir = root / "Game"
            db_dir = game_dir / "data" / "db"
            db_dir.mkdir(parents=True)
            source_db = db_dir / "fifa_ng_db.db"
            source_db.write_bytes(b"fifa-db-original")
            meta_xml = db_dir / "fifa_ng_db-meta.xml"
            meta_xml.write_text("<database />", encoding="utf-8")

            # Cria data3.big + data3.bh contendo entradas originais para testar desbloqueio e rollback
            orig_dds = _make_dds_dxt1(4, 4)
            _make_big_and_bh(
                game_dir,
                toc_entries=[("data/ui/imgassets/crest/l241.dds", orig_dds)],
                bh_extra_entries=[
                    ("data/ui/imgassets/crest/l241.dds", orig_dds),
                    ("data/ui/imgassets/heads/2dheads/p158023.dds", orig_dds),
                    ("data/sceneassets/kit/kit_241_0_0.rx3", _make_rx3_texture(8, 8, mips=2)),
                    ("data/ui/imgassets/unrelated/keep.dds", orig_dds),
                ],
                strip_data_prefix_in_bh=True,
            )
            orig_bh_bytes = (game_dir / "data3.bh").read_bytes()

            # Também coloca um arquivo solto pré-existente no escudo para validar backup de sobrescrita
            pre_loose_crest = game_dir / "data" / "ui" / "imgassets" / "crest" / "l241.dds"
            pre_loose_crest.parent.mkdir(parents=True, exist_ok=True)
            pre_loose_crest.write_bytes(b"OLD-LOOSE-CREST")

            proj_db = root / "proj.sqlite"
            assets_root = root / "proj_assets"
            backups_dir = root / "backups"
            exports_dir = root / "exports"

            init_project_db(
                project_db_path=proj_db,
                project_name="Teste GFX",
                fifa_install_path=game_dir,
                source_db_path=source_db,
                source_meta_xml=meta_xml,
            )
            with get_connection(proj_db) as conn:
                ensure_club_tables(conn)
                conn.execute("INSERT INTO nations (nationid, nationname) VALUES (45, 'Espanha')")
                conn.execute(
                    "INSERT INTO leagues (leagueid, leaguename, nationid, level) VALUES (53, 'La Liga', 45, 1)"
                )
                conn.execute(
                    "INSERT INTO teams (teamid, teamname, leagueid, nationid, assetid) VALUES (241, 'FC Barcelona', 53, 45, 241)"
                )
                conn.execute("INSERT OR IGNORE INTO playernames (nameid, name) VALUES (0, ''), (1, 'Lionel'), (2, 'Messi')")
                conn.execute(
                    """
                    INSERT INTO players (
                        playerid, firstnameid, lastnameid, commonnameid, playerjerseynameid,
                        nationality, birthdate, preferredposition1, raw_json
                    ) VALUES (158023, 1, 2, 0, 2, 45, 145000, 21, ?)
                    """,
                    (json.dumps({"face_file": "player_158023.png"}),),
                )

                # Salva as 4 imagens customizadas em assets_root
                for sub, fname, color in (
                    ("logos", "logo_241.png", (200, 30, 40, 255)),
                    ("leagues", "league_53_main.png", (240, 190, 20, 255)),
                    ("kits", "kit_241_home.png", (20, 60, 210, 255)),
                    ("faces", "player_158023.png", (210, 170, 140, 255)),
                ):
                    pdir = assets_root / sub
                    pdir.mkdir(parents=True, exist_ok=True)
                    (pdir / fname).write_bytes(_make_solid_png(16, 16, color))

                set_club_logo(conn, "proj", 241, "logo_241.png")
                set_league_logo(conn, "proj", 53, "main", "league_53_main.png")
                set_kit_image(conn, "proj", 241, "home", "kit_241_home.png")
                conn.commit()

                # Verifica decodificação pura do PNG salvo
                lw, lh, _ = load_image_rgba(assets_root / "logos" / "logo_241.png")
                self.assertEqual((lw, lh), (16, 16))

                # 1. Exportar cópia segura (não mexe em Game/)
                exp = export_patch_copy(conn, "proj", exports_dir, assets_root=assets_root)
                self.assertTrue(exp["exportado"])
                self.assertGreaterEqual(exp["graficos_exportados"], 7)

                # 2. Prévia mostra gráficos prontos e pode_aplicar=True mesmo sem edições no .db
                plan = build_patch_plan(conn, project_id="proj", assets_root=assets_root)
                self.assertTrue(plan["pode_aplicar"])
                self.assertEqual(plan["resumo"]["logos_pendentes"], 2)
                self.assertEqual(plan["resumo"]["kits_pendentes"], 1)
                self.assertEqual(plan["resumo"]["rostos_pendentes"], 1)
                self.assertEqual(plan["resumo"]["graficos_pendentes"], 4)

                # 3. Aplicar no jogo (grava DDS/RX3, destrava .bh e marca incremental)
                res = apply_patch_to_game(
                    conn, "proj", backups_dir, clean_squads=False, assets_root=assets_root
                )
                self.assertTrue(res["aplicado"])
                self.assertEqual(res["bh_atualizados"], 1)
                self.assertGreaterEqual(res["graficos_aplicados"], 7)

                # Verifica arquivos gerados no Game/data e legibilidade pelo decodificador FIFA 14
                out_crest = game_dir / "data/ui/imgassets/crest/l241.dds"
                out_crest50 = game_dir / "data/ui/imgassets/crest50x50/l241.dds"
                out_league = game_dir / "data/ui/imgassets/leagues/l53.dds"
                out_face = game_dir / "data/ui/imgassets/heads/2dheads/p158023.dds"
                out_kit = game_dir / "data/sceneassets/kit/kit_241_0_0.rx3"
                for p in (out_crest, out_crest50, out_league, out_face, out_kit):
                    self.assertTrue(p.is_file(), f"Arquivo ausente: {p}")
                    self.assertTrue(fifa14_assets.decode_asset_to_pngs(p.read_bytes()), f"Inválido: {p}")

                # Verifica que data3.bh removeu os 3 hashes conflitantes mas manteve o hash unrelated
                patched_bh = (game_dir / "data3.bh").read_bytes()
                self.assertEqual(struct.unpack_from("<I", patched_bh, 8)[0], 1)

                # 4. Segunda prévia deve vir zerada (incremental)
                plan2 = build_patch_plan(conn, project_id="proj", assets_root=assets_root)
                self.assertEqual(plan2["resumo"]["graficos_pendentes"], 0)
                self.assertFalse(plan2["pode_aplicar"])

                # 5. Rollback deve restaurar .bh, restaurar o escudo solto anterior e apagar arquivos novos
                rest = restore_backup(backups_dir, "proj", res["backup_id"])
                self.assertTrue(rest["restaurado"])
                self.assertGreater(rest["graficos_restaurados"], 0)
                self.assertEqual((game_dir / "data3.bh").read_bytes(), orig_bh_bytes)
                self.assertEqual(pre_loose_crest.read_bytes(), b"OLD-LOOSE-CREST")
                self.assertFalse(out_league.exists())
                self.assertFalse(out_face.exists())
                self.assertFalse(out_kit.exists())


if __name__ == "__main__":
    unittest.main()
