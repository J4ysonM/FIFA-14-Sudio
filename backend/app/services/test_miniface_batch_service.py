"""Testes unitários e de segurança para importação de minifaces em lote (ZIP/pasta)."""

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
from backend.app.services.gfx_exporter import collect_pending_gfx_ops
from backend.app.services.miniface_batch_service import (
    MinifaceBatchError,
    detect_image_ext,
    extract_candidate_id,
    extract_entries_from_zip,
    process_miniface_batch,
)

FAKE_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
FAKE_JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01"
FAKE_WEBP = b"RIFF\x18\x00\x00\x00WEBPVP8 "


class TestMinifaceBatchService(unittest.TestCase):
    def _setup_project(self, tmpdir: str) -> tuple[Path, Path]:
        root = Path(tmpdir)
        db_dir = root / "Game" / "data" / "db"
        db_dir.mkdir(parents=True, exist_ok=True)
        source_db = db_dir / "fifa_ng_db.db"
        source_db.write_bytes(b"mock-db")
        meta_xml = db_dir / "fifa_ng_db-meta.xml"
        meta_xml.write_text("<database />", encoding="utf-8")

        projects_dir = root / "projects"
        projects_dir.mkdir(parents=True, exist_ok=True)
        proj_db = projects_dir / "proj_mf.sqlite"
        init_project_db(
            project_db_path=proj_db,
            project_name="Teste Minifaces",
            fifa_install_path=root,
            source_db_path=source_db,
            source_meta_xml=meta_xml,
        )
        with get_connection(proj_db) as conn:
            ensure_club_tables(conn)
            conn.executemany(
                "INSERT OR IGNORE INTO playernames (nameid, name) VALUES (?, ?)",
                [
                    (1, "Lionel"),
                    (2, "Messi"),
                    (3, "Cristiano"),
                    (4, "Ronaldo"),
                    (5, "Jogador"),
                    (6, "Um"),
                    (7, "Dois"),
                ],
            )
            conn.execute(
                "INSERT OR IGNORE INTO nations (nationid, nationname) VALUES (52, 'Argentina'), (38, 'Portugal')"
            )
            conn.execute(
                "INSERT OR REPLACE INTO teams (teamid, teamname, teamnameabbr, leagueid, nationid, assetid, raw_json) "
                "VALUES (241, 'FC Barcelona', 'BAR', 53, 52, 241, '{}')"
            )
            conn.executemany(
                """
                INSERT INTO players (
                    playerid, firstnameid, lastnameid, commonnameid, nationality, birthdate,
                    preferredposition1, overallrating, potential, headassetid, raw_json
                ) VALUES (?, ?, ?, 0, ?, 148000, 25, 85, 88, ?, '{}')
                """,
                [
                    (158023, 1, 2, 52, 158023),
                    (20801, 3, 4, 38, 99001),  # headassetid único
                    (30001, 5, 6, 52, 88888),  # headassetid ambíguo
                    (30002, 5, 7, 52, 88888),  # headassetid ambíguo
                ],
            )
            conn.execute(
                "INSERT INTO teamplayerlinks (artificialkey, teamid, playerid, jerseynumber, position, raw_json) "
                "VALUES (1, 241, 158023, 10, 25, '{}')"
            )
            conn.commit()
        return proj_db, projects_dir

    def test_extract_candidate_id_and_magic_bytes(self) -> None:
        self.assertEqual(extract_candidate_id("p158023.png"), 158023)
        self.assertEqual(extract_candidate_id("158023.jpg"), 158023)
        self.assertEqual(extract_candidate_id("player_20801.webp"), 20801)
        self.assertEqual(extract_candidate_id("00158023_messi.png"), 158023)
        self.assertEqual(extract_candidate_id("head-20801.png"), 20801)
        self.assertEqual(extract_candidate_id("nested/folder/p158023.png"), 158023)
        self.assertEqual(extract_candidate_id("..\\..\\p20801.png"), 20801)
        self.assertIsNone(extract_candidate_id("sem_id_aqui.png"))

        self.assertEqual(detect_image_ext(FAKE_PNG), ".png")
        self.assertEqual(detect_image_ext(FAKE_JPG), ".jpg")
        self.assertEqual(detect_image_ext(FAKE_WEBP), ".webp")
        self.assertIsNone(detect_image_ext(b"not-an-image-script"))

    def test_zip_security_zip_slip_symlink_and_spoofed_extension(self) -> None:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            # Zip Slip tentando sair da pasta
            zf.writestr("../../evil/p158023.png", FAKE_PNG)
            # Lixo do macOS ignorado
            zf.writestr("__MACOSX/._p158023.png", FAKE_PNG)
            # Arquivo falsificado (extensão .png, conteúdo texto)
            zf.writestr("p20801.png", b"<html>fake</html>")
            # Symlink rejeitado
            sym = zipfile.ZipInfo("p99999.png")
            sym.create_system = 3
            sym.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(sym, "/etc/passwd")

        files, skipped = extract_entries_from_zip(buf.getvalue())
        self.assertEqual([name for name, _ in files], ["p158023.png", "p20801.png"])
        self.assertTrue(any("Link simbólico" in s["detalhe"] for s in skipped))

        with self.assertRaises(MinifaceBatchError):
            extract_entries_from_zip(b"corrupted-not-a-zip")

        with tempfile.TemporaryDirectory() as tmpdir:
            proj_db, projects_dir = self._setup_project(tmpdir)
            with get_connection(proj_db) as conn:
                res = process_miniface_batch(
                    conn,
                    "proj_mf",
                    files,
                    pre_skipped=skipped,
                    projects_dir=projects_dir,
                )
                self.assertEqual(res["resumo"]["importados"], 1)
                self.assertEqual(res["resumo"]["invalidos"], 2)  # symlink + spoofed .png
                # Garante que foi salvo SOMENTE dentro de projects/proj_mf_assets/faces/
                saved = projects_dir / "proj_mf_assets" / "faces" / "player_158023.png"
                self.assertTrue(saved.is_file())
                self.assertFalse((projects_dir.parent / "evil").exists())

    def test_dry_run_overwrite_headassetid_and_gfx_exporter_pickup(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            proj_db, projects_dir = self._setup_project(tmpdir)
            with get_connection(proj_db) as conn:
                # 1. Dry-run não grava nada
                dry = process_miniface_batch(
                    conn,
                    "proj_mf",
                    [
                        ("p158023.png", FAKE_PNG),
                        ("p99001.jpg", FAKE_JPG),  # headassetid único -> Ronaldo (20801)
                        ("p88888.png", FAKE_PNG),  # headassetid ambíguo -> sem correspondência
                        ("158023_dup.png", FAKE_PNG),  # duplicado no lote
                    ],
                    dry_run=True,
                    projects_dir=projects_dir,
                )
                self.assertTrue(dry["dry_run"])
                self.assertEqual(dry["resumo"]["importados"], 2)
                self.assertEqual(dry["resumo"]["sem_correspondencia"], 1)
                self.assertEqual(dry["resumo"]["duplicados_no_lote"], 1)
                self.assertFalse((projects_dir / "proj_mf_assets" / "faces").exists())

                # 2. Importação real
                applied = process_miniface_batch(
                    conn,
                    "proj_mf",
                    [
                        ("p158023.png", FAKE_PNG),
                        ("p99001.jpg", FAKE_JPG),
                    ],
                    dry_run=False,
                    projects_dir=projects_dir,
                )
                self.assertEqual(applied["resumo"]["importados"], 2)
                self.assertTrue((projects_dir / "proj_mf_assets" / "faces" / "player_158023.png").is_file())
                self.assertTrue((projects_dir / "proj_mf_assets" / "faces" / "player_20801.jpg").is_file())

                # 3. Sem overwrite -> preserva foto existente
                skip = process_miniface_batch(
                    conn,
                    "proj_mf",
                    [("p158023.webp", FAKE_WEBP)],
                    overwrite=False,
                    projects_dir=projects_dir,
                )
                self.assertEqual(skip["resumo"]["ignorados_existente"], 1)
                self.assertTrue((projects_dir / "proj_mf_assets" / "faces" / "player_158023.png").is_file())
                self.assertFalse((projects_dir / "proj_mf_assets" / "faces" / "player_158023.webp").exists())

                # 4. Com overwrite -> substitui e apaga extensão antiga (.png)
                rep = process_miniface_batch(
                    conn,
                    "proj_mf",
                    [("p158023.webp", FAKE_WEBP)],
                    overwrite=True,
                    projects_dir=projects_dir,
                )
                self.assertEqual(rep["resumo"]["substituidos"], 1)
                self.assertFalse((projects_dir / "proj_mf_assets" / "faces" / "player_158023.png").exists())
                self.assertTrue((projects_dir / "proj_mf_assets" / "faces" / "player_158023.webp").is_file())

                # 5. Patcher / gfx_exporter detecta ambas como player_face pendentes
                ops = collect_pending_gfx_ops(
                    conn, "proj_mf", assets_root=projects_dir / "proj_mf_assets"
                )
                keys = sorted(op["asset_key"] for op in ops if op["kind"] == "player_face")
                self.assertEqual(keys, ["player_face:158023", "player_face:20801"])

                # 6. Audit log registrou a operação
                audit = conn.execute(
                    "SELECT COUNT(*) FROM audit_log WHERE action = 'importacao_minifaces_lote'"
                ).fetchone()[0]
                self.assertEqual(int(audit), 2)


if __name__ == "__main__":
    unittest.main()
