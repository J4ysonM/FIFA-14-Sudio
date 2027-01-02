"""Testes unitários para o Regenerador Completo de `.bh` (scan, limpeza, TOC e rollback)."""

from __future__ import annotations

import json
import struct
import tempfile
import unittest
from pathlib import Path

from backend.app.db.init_db import get_connection, init_project_db
from backend.app.services.bh_regenerator import (
    BhRegeneratorError,
    list_bh_backups,
    regenerate_bh_files,
    restore_bh_backup,
    scan_bh_status,
)
from backend.app.services.fifa14_assets import _ea_hash


def _make_bigf(entries: list[tuple[str, bytes]]) -> bytes:
    toc = bytearray()
    # Calcula tamanho do TOC
    toc_size = 16
    for name, _payload in entries:
        toc_size += 8 + len(name.encode("latin1")) + 1
    body = bytearray()
    cur_off = toc_size
    for name, payload in entries:
        toc.extend(struct.pack(">II", cur_off, len(payload)))
        toc.extend(name.encode("latin1") + b"\x00")
        body.extend(payload)
        cur_off += len(payload)
    header = struct.pack(">4sIII", b"BIGF", cur_off, len(entries), toc_size)
    return header + bytes(toc) + bytes(body)


def _make_bh(records: list[tuple[int, int, int]]) -> bytes:
    header = bytearray(16)
    header[0:4] = b"BINF"
    struct.pack_into("<I", header, 8, len(records))
    body = bytearray()
    for h, off, sz in records:
        body.extend(struct.pack("<III", h, off, sz))
    return bytes(header) + bytes(body)


class TestBhRegenerator(unittest.TestCase):
    def _setup_game(self, tmpdir: str) -> tuple[Path, Path, Path, Path, Path]:
        root = Path(tmpdir)
        game_dir = root / "Game"
        db_dir = game_dir / "data" / "db"
        heads_dir = game_dir / "data" / "ui" / "imgassets" / "heads" / "2dheads"
        db_dir.mkdir(parents=True, exist_ok=True)
        heads_dir.mkdir(parents=True, exist_ok=True)

        source_db = db_dir / "fifa_ng_db.db"
        source_db.write_bytes(b"mock-db")
        meta_xml = db_dir / "fifa_ng_db-meta.xml"
        meta_xml.write_text("<database />", encoding="utf-8")

        # Arquivo solto (deve conflitar com data0.bh)
        (heads_dir / "p158023.dds").write_bytes(b"DDS loose face")

        # data0.big + data0.bh (com 1 entrada limpa, 1 conflitante, 1 duplicada, 1 corrompida)
        big0 = game_dir / "data0.big"
        big0.write_bytes(b"0" * 1024)
        h_clean = _ea_hash("data/ui/imgassets/crest/l1.dds", 5381, False)
        h_conflict = _ea_hash("data/ui/imgassets/heads/2dheads/p158023.dds", 5381, False)
        h_db = _ea_hash("data/db/fifa_ng_db.db", 5381, False)
        bh0 = game_dir / "data0.bh"
        bh0.write_bytes(
            _make_bh(
                [
                    (h_clean, 16, 100),
                    (h_conflict, 128, 64),
                    (h_clean, 16, 100),  # duplicada
                    (0xDEADBEEF, 2000, 500),  # fora dos limites de data0.big
                    (h_db, 200, 50),  # db (ignorado se ignore_db=True)
                ]
            )
        )

        # data1.big sem data1.bh (para testar reconstrução pelo TOC)
        big1 = game_dir / "data1.big"
        big1.write_bytes(
            _make_bigf(
                [
                    ("data/ui/imgassets/heads/2dheads/p158023.dds", b"OLD_DDS_DATA_1234"),
                    ("data/sceneassets/kit/kit_241_0_0.rx3", b"RX3_KIT_PAYLOAD_9999"),
                ]
            )
        )

        backup_root = root / "backups"
        proj_db = root / "project.sqlite"
        init_project_db(
            project_db_path=proj_db,
            project_name="Teste BH",
            fifa_install_path=root,
            source_db_path=source_db,
            source_meta_xml=meta_xml,
        )
        return game_dir, proj_db, backup_root, bh0, big1.with_suffix(".bh")

    def test_scan_regenerate_idempotent_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            _game_dir, proj_db, backup_root, bh0, bh1 = self._setup_game(tmpdir)
            orig_bh0 = bh0.read_bytes()

            with get_connection(proj_db) as conn:
                scan1 = scan_bh_status(conn, ignore_db=True)
                self.assertTrue(scan1["disponivel"])
                self.assertEqual(scan1["resumo"]["total_bh"], 1)
                self.assertEqual(scan1["resumo"]["sem_bh"], 1)
                self.assertEqual(scan1["resumo"]["conflitos_soltos"], 1)
                self.assertEqual(scan1["resumo"]["duplicadas"], 1)
                self.assertEqual(scan1["resumo"]["corrompidas"], 1)

                # Com ignore_db=False, o arquivo em data/db também aparece como conflito
                scan_with_db = scan_bh_status(conn, ignore_db=False)
                self.assertEqual(scan_with_db["resumo"]["conflitos_soltos"], 2)

                # Regenera: limpa data0.bh e cria data1.bh a partir do TOC BIGF
                regen = regenerate_bh_files(
                    conn,
                    project_id="proj_bh",
                    backup_root=backup_root,
                    ignore_db=True,
                )
                self.assertTrue(regen["ok"])
                self.assertTrue(regen["alterado"])
                self.assertEqual(regen["resumo"]["arquivos_alterados"], 1)
                self.assertEqual(regen["resumo"]["arquivos_criados"], 1)
                self.assertEqual(regen["resumo"]["conflitos_removidos"], 2)  # 1 em bh0 + 1 no TOC de big1
                self.assertEqual(regen["resumo"]["duplicadas_removidas"], 1)
                self.assertEqual(regen["resumo"]["corrompidas_removidas"], 1)
                self.assertTrue(bh1.is_file())

                # Re-scan deve estar totalmente limpo
                scan2 = scan_bh_status(conn, ignore_db=True)
                self.assertEqual(scan2["resumo"]["conflitos_soltos"], 0)
                self.assertEqual(scan2["resumo"]["duplicadas"], 0)
                self.assertEqual(scan2["resumo"]["corrompidas"], 0)
                self.assertEqual(scan2["resumo"]["sem_bh"], 0)

                # Rodar novamente é idempotente
                regen2 = regenerate_bh_files(
                    conn,
                    project_id="proj_bh",
                    backup_root=backup_root,
                    ignore_db=True,
                )
                self.assertFalse(regen2["alterado"])

                # Lista backups e restaura
                bks = list_bh_backups(backup_root, "proj_bh")
                self.assertEqual(len(bks), 1)
                bkp_id = bks[0]["backup_id"]

                with self.assertRaises(BhRegeneratorError):
                    restore_bh_backup(conn, project_id="proj_bh", backup_root=backup_root, backup_id="../evil")

                rest = restore_bh_backup(conn, project_id="proj_bh", backup_root=backup_root, backup_id=bkp_id)
                self.assertEqual(rest["restaurados"], 1)
                self.assertEqual(rest["removidos"], 1)
                self.assertEqual(bh0.read_bytes(), orig_bh0)
                self.assertFalse(bh1.exists())

    def test_tampered_backup_rejected_and_rebuild_from_big(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            _game_dir, proj_db, backup_root, bh0, bh1 = self._setup_game(tmpdir)
            with get_connection(proj_db) as conn:
                regen = regenerate_bh_files(
                    conn,
                    project_id="proj_bh",
                    backup_root=backup_root,
                    rebuild_from_big=True,
                )
                self.assertTrue(regen["alterado"])
                self.assertTrue(bh1.is_file())
                bkp_id = regen["backup_id"]

                # Adultera o arquivo salvo no backup -> restauração deve falhar pela checagem SHA-256
                bkp_dir = backup_root / "proj_bh" / bkp_id
                manifest = json.loads((bkp_dir / "manifest.json").read_text(encoding="utf-8"))
                saved_rel = next(e["backup_file"] for e in manifest["entries"] if e["backup_file"])
                (bkp_dir / saved_rel).write_bytes(b"TAMPERED")

                with self.assertRaises(BhRegeneratorError):
                    restore_bh_backup(conn, project_id="proj_bh", backup_root=backup_root, backup_id=bkp_id)

                # bh0 ainda íntegro (não foi sobrescrito pelo backup corrompido)
                self.assertTrue(bh0.is_file())


if __name__ == "__main__":
    unittest.main()
