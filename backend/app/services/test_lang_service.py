"""Testes unitários para edição, sincronização e rollback de arquivos de idioma (LanguageStrings)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.app.core.safety import apply_lang_with_backup, create_backup, restore_backup
from backend.app.db.init_db import get_connection, init_project_db
from backend.app.services.clubs_service import ensure_club_tables
from backend.app.services.lang_service import (
    LangServiceError,
    clear_applied_lang_overrides,
    collect_pending_lang_batches,
    delete_lang_override,
    discover_project_lang_dbs,
    list_lang_strings,
    resolve_allowed_lang_db,
    sync_project_names_to_lang,
    upsert_lang_override,
)
from backend.app.services.patcher import build_patch_plan


class TestLangService(unittest.TestCase):
    def _setup_game_tree(self, tmpdir: str) -> tuple[Path, Path, Path, Path, Path]:
        root = Path(tmpdir)
        db_dir = root / "Game" / "data" / "db"
        loc_dir = root / "Game" / "data" / "loc"
        db_dir.mkdir(parents=True, exist_ok=True)
        loc_dir.mkdir(parents=True, exist_ok=True)

        source_db = db_dir / "fifa_ng_db.db"
        source_db.write_bytes(b"mock-main-db")
        meta_xml = db_dir / "fifa_ng_db-meta.xml"
        meta_xml.write_text("<database />", encoding="utf-8")

        por_br = loc_dir / "por_br.db"
        por_br.write_bytes(b"original-por-br-bytes")
        (loc_dir / "por_br-meta.xml").write_text("<database><table name='LanguageStrings'/></database>", encoding="utf-8")
        eng_us = loc_dir / "eng_us.db"
        eng_us.write_bytes(b"original-eng-us-bytes")

        proj_db = root / "project.sqlite"
        init_project_db(
            project_db_path=proj_db,
            project_name="Teste Idioma",
            fifa_install_path=root,
            source_db_path=source_db,
            source_meta_xml=meta_xml,
        )
        return root, proj_db, source_db, por_br, eng_us

    def test_discover_and_allowlist_lang_dbs(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root, proj_db, _src, por_br, _eng = self._setup_game_tree(tmpdir)
            outside = root.parent / "evil.db"
            with get_connection(proj_db) as conn:
                files = discover_project_lang_dbs(conn)
                names = [f["nome"] for f in files]
                self.assertEqual(names[:2], ["por_br.db", "eng_us.db"])
                self.assertNotIn("fifa_ng_db.db", names)
                self.assertIsNotNone(files[0]["meta_xml"])

                resolved = resolve_allowed_lang_db(conn, str(por_br))
                self.assertEqual(resolved["nome"], "por_br.db")

                with self.assertRaises(LangServiceError) as ctx:
                    resolve_allowed_lang_db(conn, str(outside))
                self.assertEqual(ctx.exception.status_code, 403)

    def test_list_save_revert_sync_and_patch_preview(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            _root, proj_db, _src, por_br, _eng = self._setup_game_tree(tmpdir)
            fake_rows = [
                {"hashid": 100, "stringid": "TeamName_241", "sourcetext": "FC Barcelona"},
                {"hashid": 101, "stringid": "TeamName_Abbr15_241", "sourcetext": "FC Barcelona"},
                {"hashid": 200, "stringid": "LeagueName_53", "sourcetext": "Liga BBVA"},
                {"hashid": 201, "stringid": "LeagueName_Abbr3_53", "sourcetext": "ESP"},
                {"hashid": 300, "stringid": "StadiumName_1", "sourcetext": "Camp Nou"},
            ]
            fake_cols = {"hash": "hashid", "stringid": "stringid", "text": "sourcetext"}

            with get_connection(proj_db) as conn:
                ensure_club_tables(conn)
                conn.execute("INSERT OR IGNORE INTO nations (nationid, nationname) VALUES (45, 'Espanha')")
                conn.execute(
                    """
                    INSERT OR REPLACE INTO leagues
                        (leagueid, leaguename, leagueabbr, nationid, level, is_custom, is_modified, raw_json)
                    VALUES (53, 'La Liga EA Sports', 'LAL', 45, 1, 0, 1, '{}')
                    """
                )
                conn.execute(
                    """
                    INSERT OR REPLACE INTO teams
                        (teamid, teamname, teamnameabbr, leagueid, nationid, assetid, raw_json)
                    VALUES (241, 'Barça FC', 'BAR', 53, 45, 241, '{}')
                    """
                )
                conn.commit()

                with mock.patch(
                    "backend.app.services.lang_service._read_lang_rows",
                    return_value=(fake_rows, fake_cols),
                ):
                    sync_res = sync_project_names_to_lang(conn, str(por_br), only_modified_entities=False)
                    self.assertEqual(sync_res["sincronizados"], 4)

                    page = list_lang_strings(conn, str(por_br), category="modificados")
                    self.assertEqual(page["contadores"]["modificados"], 4)
                    self.assertEqual(page["contadores"]["stadium"], 1)

                    # Volta texto para o original -> remove override automaticamente
                    res_revert = upsert_lang_override(
                        conn,
                        lang_db_path=str(por_br),
                        hashid=100,
                        new_text="FC Barcelona",
                        stringid="TeamName_241",
                        original_text="FC Barcelona",
                    )
                    self.assertTrue(res_revert.get("removido"))

                    # Remove um override manualmente
                    del_res = delete_lang_override(conn, str(por_br), 201)
                    self.assertTrue(del_res["removido"])

                batches = collect_pending_lang_batches(conn)
                self.assertEqual(len(batches), 1)
                self.assertEqual(batches[0]["total"], 2)

                plan = build_patch_plan(conn, project_id="proj_lang")
                self.assertEqual(plan["resumo"]["idioma_pendentes"], 2)
                self.assertTrue(any(i["tipo"] == "texto_idioma" for i in plan["itens"]))

                removed = clear_applied_lang_overrides(conn, [str(por_br)])
                self.assertEqual(removed, 2)
                self.assertEqual(collect_pending_lang_batches(conn), [])

    def test_apply_lang_with_backup_and_restore(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root, _proj_db, source_db, por_br, _eng = self._setup_game_tree(tmpdir)
            backup_root = root / "backups"
            backup = create_backup(
                source_db=source_db,
                backup_root=backup_root,
                project_id="proj_lang",
                label="Backup idioma",
            )
            staged = root / "staged_por_br.db"
            staged.write_bytes(b"patched-por-br-bytes")

            stats = apply_lang_with_backup([(staged, por_br)], Path(backup["backup_dir"]))
            self.assertEqual(stats["lang_updated"], 1)
            self.assertEqual(por_br.read_bytes(), b"patched-por-br-bytes")

            restored = restore_backup(backup_root, "proj_lang", backup["backup_id"])
            self.assertEqual(restored["idiomas_restaurados"], 1)
            self.assertEqual(por_br.read_bytes(), b"original-por-br-bytes")


if __name__ == "__main__":
    unittest.main()
