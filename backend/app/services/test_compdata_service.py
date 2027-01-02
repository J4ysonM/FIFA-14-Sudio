"""Testes unitários para edição, validação, deslocamento de calendário e rollback de compdata."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from backend.app.db.init_db import get_connection, init_project_db
from backend.app.services.clubs_service import ensure_club_tables
from backend.app.services.compdata_service import (
    CompdataError,
    apply_compdata_to_game,
    get_compdata_file,
    list_compdata_backups,
    restore_compdata_backup,
    save_compdata_file,
    shift_schedule_days,
    sync_compdata_from_game,
    validate_compdata,
)


class TestCompdataService(unittest.TestCase):
    def _setup_game(self, tmpdir: str) -> tuple[Path, Path, Path, Path]:
        root = Path(tmpdir)
        game_dir = root / "Game"
        db_dir = game_dir / "data" / "db"
        comp_dir = game_dir / "data" / "compdata"
        db_dir.mkdir(parents=True, exist_ok=True)
        comp_dir.mkdir(parents=True, exist_ok=True)

        source_db = db_dir / "fifa_ng_db.db"
        source_db.write_bytes(b"mock-db")
        meta_xml = db_dir / "fifa_ng_db-meta.xml"
        meta_xml.write_text("<database />", encoding="utf-8")
        (game_dir / "data0.big").write_bytes(b"BIGF" + b"\x00" * 12)

        (comp_dir / "compobj.txt").write_text(
            "1,0,ROOT,World,0\n"
            "10,3,BRA,Brasileirao,1\n"
            "20,3,ORPH,OrphanCup,999\n",
            encoding="utf-8",
        )
        (comp_dir / "settings.txt").write_text(
            "10,num_teams,4\n"
            "10,num_games,2\n",
            encoding="utf-8",
        )
        (comp_dir / "initteams.txt").write_text(
            "10,0,1043\n"
            "10,1,999999\n",  # clube inexistente
            encoding="utf-8",
        )
        (comp_dir / "advancement.txt").write_text(
            "10,0,888,0\n",  # destino inexistente
            encoding="utf-8",
        )
        (comp_dir / "schedule.txt").write_text(
            "10,30,1,2,20,1600\n"
            "10,30,1,2,20,1800\n"  # sobreposição
            "10,400,2,20,2,1600\n"  # dia inválido + min > max
            "20,360,1,2,16,2000\n",
            encoding="utf-8",
        )

        backup_root = root / "backups"
        proj_db = root / "project.sqlite"
        init_project_db(
            project_db_path=proj_db,
            project_name="Teste Compdata",
            fifa_install_path=root,
            source_db_path=source_db,
            source_meta_xml=meta_xml,
        )
        with get_connection(proj_db) as conn:
            ensure_club_tables(conn)
            conn.execute("INSERT OR IGNORE INTO nations (nationid, nationname) VALUES (54, 'Brasil')")
            conn.execute(
                "INSERT OR REPLACE INTO leagues (leagueid, leaguename, leagueabbr, nationid, level, is_custom, is_modified, raw_json) "
                "VALUES (7, 'Brasileirao', 'BRA', 54, 1, 0, 0, '{}')"
            )
            conn.execute(
                "INSERT OR REPLACE INTO teams (teamid, teamname, teamnameabbr, leagueid, nationid, assetid, raw_json) "
                "VALUES (1043, 'Flamengo', 'FLA', 7, 54, 1043, '{}')"
            )
            conn.commit()
        return proj_db, backup_root, comp_dir, game_dir

    def test_sync_parse_validate_shift_apply_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            proj_db, backup_root, comp_dir, _game_dir = self._setup_game(tmpdir)
            orig_schedule = (comp_dir / "schedule.txt").read_text(encoding="utf-8")

            with get_connection(proj_db) as conn:
                # Validação de nome seguro
                with self.assertRaises(CompdataError):
                    save_compdata_file(conn, "../evil.txt", "bad")
                with self.assertRaises(CompdataError):
                    save_compdata_file(conn, "script.exe", "bad")

                # Sincroniza arquivos soltos do jogo
                sync = sync_compdata_from_game(conn, force=False)
                self.assertTrue(sync["ok"])
                self.assertEqual(sync["importados"], 5)

                # Verifica parse estruturado com nome do clube real
                init_detail = get_compdata_file(conn, "initteams.txt")
                self.assertEqual(init_detail["parsed"]["tipo"], "initteams")
                self.assertEqual(init_detail["parsed"]["itens"][0]["teamname"], "Flamengo")
                self.assertTrue(init_detail["parsed"]["itens"][0]["valido"])
                self.assertFalse(init_detail["parsed"]["itens"][1]["valido"])

                # Validador detecta erros/avisos reais
                val = validate_compdata(conn)
                codes = {d["codigo"] for d in val["diagnosticos"]}
                self.assertIn("COMPOBJ_PARENT_ORFAO", codes)
                self.assertIn("ADV_DESTINO_INVALIDO", codes)
                self.assertIn("INITTEAMS_CLUBE_INEXISTENTE", codes)
                self.assertIn("NUM_TEAMS_DIVERGENTE", codes)
                self.assertIn("SCHEDULE_DIA_INVALIDO", codes)
                self.assertIn("SCHEDULE_FAIXA_TIMES", codes)
                self.assertIn("SCHEDULE_SOBREPOSICAO", codes)

                # Desloca calendário apenas da competição 20 (360 + 10 -> clamp em 365)
                shifted = shift_schedule_days(conn, day_delta=10, compobjid=20)
                self.assertEqual(shifted["rodadas_alteradas"], 1)
                self.assertIn("20,365,1,2,16,2000", shifted["content"])
                self.assertIn("10,30,1,2,20,1600", shifted["content"])

                # Grava no jogo com backup SHA-256
                applied = apply_compdata_to_game(
                    conn,
                    project_id="proj_cd",
                    backup_root=backup_root,
                )
                self.assertTrue(applied["ok"])
                self.assertEqual(applied["aplicados"], 1)
                bkp_id = applied["backup_id"]
                self.assertIn("20,365,1,2,16,2000", (comp_dir / "schedule.txt").read_text(encoding="utf-8"))

                # Rollback restaura conteúdo original
                bks = list_compdata_backups(backup_root, "proj_cd")
                self.assertEqual(len(bks), 1)

                with self.assertRaises(CompdataError):
                    restore_compdata_backup(conn, project_id="proj_cd", backup_root=backup_root, backup_id="../evil")

                rest = restore_compdata_backup(
                    conn,
                    project_id="proj_cd",
                    backup_root=backup_root,
                    backup_id=bkp_id,
                )
                self.assertEqual(rest["restaurados"], 1)
                self.assertEqual((comp_dir / "schedule.txt").read_text(encoding="utf-8"), orig_schedule)

                # Adulterar backup é bloqueado por SHA-256
                bkp_dir = backup_root / "proj_cd" / bkp_id
                mf = json.loads((bkp_dir / "manifest.json").read_text(encoding="utf-8"))
                saved_rel = mf["entries"][0]["backup_file"]
                (bkp_dir / saved_rel).write_bytes(b"TAMPERED")
                with self.assertRaises(CompdataError):
                    restore_compdata_backup(
                        conn,
                        project_id="proj_cd",
                        backup_root=backup_root,
                        backup_id=bkp_id,
                    )


if __name__ == "__main__":
    unittest.main()
