"""Testes unitários e de segurança para exportação/importação de pacotes `.fifa14mod.zip`."""

from __future__ import annotations

import io
import json
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

from backend.app.db.init_db import get_connection, init_project_db
from backend.app.services.clubs_service import ensure_club_tables
from backend.app.services.compdata_service import save_compdata_file
from backend.app.services.lang_service import ensure_lang_tables
from backend.app.services.modpack_service import ModpackError, export_modpack, import_modpack
from backend.app.services.world_service import create_formation, create_manager, create_stadium

FAKE_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
FAKE_JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01"


class TestModpackService(unittest.TestCase):
    def _create_project(self, root: Path, pid: str, name: str) -> tuple[Path, Path]:
        db_dir = root / "Game" / "data" / "db"
        db_dir.mkdir(parents=True, exist_ok=True)
        src_db = db_dir / "fifa_ng_db.db"
        if not src_db.exists():
            src_db.write_bytes(b"mock-db")
        meta = db_dir / "fifa_ng_db-meta.xml"
        if not meta.exists():
            meta.write_text("<database />", encoding="utf-8")

        projects_dir = root / "projects"
        projects_dir.mkdir(parents=True, exist_ok=True)
        proj_db = projects_dir / f"{pid}.sqlite"
        init_project_db(
            project_db_path=proj_db,
            project_name=name,
            fifa_install_path=root,
            source_db_path=src_db,
            source_meta_xml=meta,
        )
        with get_connection(proj_db) as conn:
            ensure_club_tables(conn)
            ensure_lang_tables(conn)
            conn.execute("INSERT OR IGNORE INTO nations (nationid, nationname) VALUES (54, 'Brasil')")
            conn.commit()
        return proj_db, projects_dir

    def test_full_roundtrip_export_preview_import_and_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            db_a, projects_dir = self._create_project(root, "proj_a", "Projeto A")
            db_b, _ = self._create_project(root, "proj_b", "Projeto B")

            # Popula ativos gráficos no projeto A
            a_assets = projects_dir / "proj_a_assets"
            for sub, fn, blob in (
                ("faces", "player_250001.png", FAKE_PNG),
                ("logos", "club_1043.png", FAKE_PNG),
                ("kits", "kit_1043_home.jpg", FAKE_JPG),
                ("leagues", "league_7.png", FAKE_PNG),
            ):
                d = a_assets / sub
                d.mkdir(parents=True, exist_ok=True)
                (d / fn).write_bytes(blob)

            with get_connection(db_a) as conn_a:
                conn_a.execute("INSERT INTO playernames (nameid, name) VALUES (50001, 'Craque'), (50002, 'Teste')")
                conn_a.execute(
                    """
                    INSERT INTO players (
                        playerid, firstnameid, lastnameid, commonnameid, nationality, birthdate,
                        preferredposition1, overallrating, potential, is_custom, is_modified, raw_json
                    ) VALUES (250001, 50001, 50002, 0, 54, 150000, 25, 88, 92, 1, 1, ?)
                    """,
                    (json.dumps({"face_file": "player_250001.png"}),),
                )
                conn_a.execute(
                    """
                    INSERT INTO leagues (leagueid, leaguename, leagueabbr, nationid, level, is_custom, is_modified, raw_json)
                    VALUES (7, 'Brasileirão Mod', 'BRM', 54, 1, 0, 1, ?)
                    """,
                    (json.dumps({"logo_256_file": "league_7.png"}),),
                )
                conn_a.execute(
                    """
                    INSERT INTO teams (teamid, teamname, teamnameabbr, leagueid, nationid, assetid, raw_json)
                    VALUES (1043, 'Flamengo Mod', 'FLA', 7, 54, 1043, ?)
                    """,
                    (json.dumps({"is_modified": True}),),
                )
                conn_a.execute(
                    "INSERT INTO teamplayerlinks (artificialkey, teamid, playerid, jerseynumber, position, raw_json) "
                    "VALUES (9001, 1043, 250001, 9, 25, '{}')"
                )
                conn_a.execute(
                    "INSERT INTO team_assets (teamid, logo_path) VALUES (1043, 'club_1043.png')"
                )
                conn_a.execute(
                    "INSERT INTO team_kits (teamid, kit_type, image_path, is_modified) VALUES (1043, 'home', 'kit_1043_home.jpg', 1)"
                )
                create_stadium(conn_a, {"name": "Maracanã Mod", "capacity": 80000, "nationid": 54, "yearbuilt": 1950})
                create_manager(conn_a, {"firstname": "Técnico", "surname": "Mod", "teamid": 1043})
                create_formation(conn_a, {"formationname": "4-3-3 Mod", "teamid": 1043})
                conn_a.execute(
                    """
                    INSERT INTO lang_overrides (lang_db_path, hashid, stringid, original_text, new_text, entity_type, entity_id)
                    VALUES ('por_br.db', 123, 'TeamName_1043', 'Flamengo', 'Mengão', 'team', 1043)
                    """
                )
                save_compdata_file(conn_a, "schedule.txt", "10,30,1,2,20,1600\n")
                conn_a.commit()

                zip_name, zip_bytes, manifest = export_modpack(
                    conn_a,
                    "proj_a",
                    name="Pacote Brasil 2026",
                    author="Modder",
                    description="Completo",
                    projects_dir=projects_dir,
                )
                self.assertTrue(zip_name.endswith(".fifa14mod.zip"))
                self.assertEqual(manifest["contadores"]["jogadores"], 1)
                self.assertEqual(manifest["contadores"]["imagens"], 4)
                self.assertEqual(manifest["contadores"]["compdata"], 1)

            with get_connection(db_b) as conn_b:
                # 1. Dry-run não grava nada
                preview = import_modpack(
                    conn_b,
                    "proj_b",
                    zip_bytes,
                    dry_run=True,
                    projects_dir=projects_dir,
                )
                self.assertTrue(preview["dry_run"])
                self.assertEqual(preview["resumo"]["jogadores"], 1)
                self.assertEqual(preview["resumo"]["imagens"], 4)
                self.assertEqual(conn_b.execute("SELECT COUNT(*) FROM players").fetchone()[0], 0)

                # 2. Importação real
                applied = import_modpack(
                    conn_b,
                    "proj_b",
                    zip_bytes,
                    dry_run=False,
                    overwrite=True,
                    projects_dir=projects_dir,
                )
                self.assertFalse(applied["dry_run"])
                self.assertEqual(applied["resumo"]["jogadores"], 1)
                self.assertEqual(applied["resumo"]["clubes"], 1)
                self.assertEqual(applied["resumo"]["ligas"], 1)
                self.assertEqual(applied["resumo"]["estadios"], 1)
                self.assertEqual(applied["resumo"]["treinadores"], 1)
                self.assertEqual(applied["resumo"]["formacoes"], 1)
                self.assertEqual(applied["resumo"]["textos_idioma"], 1)
                self.assertEqual(applied["resumo"]["compdata"], 1)
                self.assertEqual(applied["resumo"]["imagens"], 4)

                # Confere imagens copiadas para projeto B
                b_assets = projects_dir / "proj_b_assets"
                self.assertTrue((b_assets / "faces" / "player_250001.png").is_file())
                self.assertTrue((b_assets / "logos" / "club_1043.png").is_file())
                self.assertTrue((b_assets / "kits" / "kit_1043_home.jpg").is_file())
                self.assertTrue((b_assets / "leagues" / "league_7.png").is_file())

                # 3. Sem overwrite não altera jogador já existente
                conn_b.execute("UPDATE players SET overallrating = 99 WHERE playerid = 250001")
                conn_b.commit()
                import_modpack(
                    conn_b,
                    "proj_b",
                    zip_bytes,
                    dry_run=False,
                    overwrite=False,
                    projects_dir=projects_dir,
                )
                ovr = conn_b.execute("SELECT overallrating FROM players WHERE playerid = 250001").fetchone()[0]
                self.assertEqual(int(ovr), 99)

    def test_security_rejects_tampered_checksum_symlink_and_zip_slip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            db_a, projects_dir = self._create_project(root, "proj_s", "Segurança")

            # Zip Slip
            buf_slip = io.BytesIO()
            with zipfile.ZipFile(buf_slip, "w") as zf:
                zf.writestr("../evil.txt", b"bad")
            with get_connection(db_a) as conn:
                with self.assertRaises(ModpackError):
                    import_modpack(conn, "proj_s", buf_slip.getvalue(), projects_dir=projects_dir)

                # Symlink
                buf_sym = io.BytesIO()
                with zipfile.ZipFile(buf_sym, "w") as zf:
                    info = zipfile.ZipInfo("manifest.json")
                    info.create_system = 3
                    info.external_attr = (stat.S_IFLNK | 0o777) << 16
                    zf.writestr(info, "/etc/passwd")
                with self.assertRaises(ModpackError):
                    import_modpack(conn, "proj_s", buf_sym.getvalue(), projects_dir=projects_dir)

                # Checksum adulterado
                _, good_zip, _ = export_modpack(conn, "proj_s", name="Good", projects_dir=projects_dir)
                buf_tamper = io.BytesIO()
                with zipfile.ZipFile(io.BytesIO(good_zip), "r") as zin, zipfile.ZipFile(buf_tamper, "w") as zout:
                    for item in zin.infolist():
                        data = zin.read(item.filename)
                        if item.filename == "data.json":
                            data = data.replace(b"[]", b"[{}]", 1)
                        zout.writestr(item.filename, data)
                with self.assertRaises(ModpackError):
                    import_modpack(conn, "proj_s", buf_tamper.getvalue(), projects_dir=projects_dir)


if __name__ == "__main__":
    unittest.main()
