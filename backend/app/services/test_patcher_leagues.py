"""Testes unitários para validação e geração de patch da aba Ligas."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.app.db.init_db import get_connection, init_project_db
from backend.app.services.clubs_service import (
    clear_league_logo,
    create_league,
    delete_league,
    ensure_club_tables,
    set_league_logo,
    swap_league_ids,
    update_league,
)
from backend.app.services.patcher import _mark_exported_clean, build_patch_plan
from backend.app.services.validator import validate_project

MOCK_META_XML = """<?xml version="1.0" encoding="utf-8"?>
<database>
  <table name="leagues">
    <field name="leagueid" type="INTEGER" key="true" rangelow="1" rangehigh="99999" />
    <field name="leaguename" type="STRING" />
    <field name="countryid" type="INTEGER" rangelow="0" rangehigh="9999" />
    <field name="level" type="INTEGER" rangelow="1" rangehigh="10" />
    <field name="leaguetimeslice" type="INTEGER" rangelow="0" rangehigh="100" />
  </table>
  <table name="teams">
    <field name="teamid" type="INTEGER" key="true" rangelow="1" rangehigh="999999" />
    <field name="teamname" type="STRING" />
    <field name="nationid" type="INTEGER" rangelow="0" rangehigh="9999" />
    <field name="assetid" type="INTEGER" rangelow="0" rangehigh="999999" />
  </table>
  <table name="leagueteamlinks">
    <field name="leagueid" type="INTEGER" key="true" rangelow="1" rangehigh="99999" />
    <field name="teamid" type="INTEGER" key="true" rangelow="1" rangehigh="999999" />
    <field name="artificialkey" type="INTEGER" rangelow="0" rangehigh="999999" />
  </table>
</database>
"""


class TestPatcherLeagues(unittest.TestCase):
    def _setup_project(self, tmpdir: str) -> tuple[Path, Path, Path]:
        root = Path(tmpdir)
        source_db = root / "fifa_ng_db.db"
        source_db.write_bytes(b"mock-db-bytes")
        meta_xml = root / "fifa_ng_db-meta.xml"
        meta_xml.write_text(MOCK_META_XML, encoding="utf-8")
        proj_db = root / "proj.sqlite"
        init_project_db(
            project_db_path=proj_db,
            project_name="Teste Ligas",
            fifa_install_path=root,
            source_db_path=source_db,
            source_meta_xml=meta_xml,
        )
        with get_connection(proj_db) as conn:
            ensure_club_tables(conn)
            conn.execute(
                "INSERT INTO nations (nationid, nationname) VALUES (14, 'Inglaterra'), (45, 'Espanha')"
            )
            conn.execute(
                """
                INSERT INTO leagues (leagueid, leaguename, leagueabbr, nationid, level, is_custom, is_modified, raw_json)
                VALUES
                  (13, 'Barclays PL', 'BPL', 14, 1, 0, 0, ?),
                  (53, 'Liga BBVA', 'BBVA', 45, 1, 0, 0, ?),
                  (77, 'Liga Removivel', 'REM', 14, 2, 0, 0, ?)
                """,
                (
                    json.dumps({"leagueid": 13, "countryid": 14, "level": 1, "leaguetimeslice": 7}),
                    json.dumps({"leagueid": 53, "countryid": 45, "level": 1, "leaguetimeslice": 9}),
                    json.dumps({"leagueid": 77, "countryid": 14, "level": 2, "leaguetimeslice": 5}),
                ),
            )
            conn.execute(
                """
                INSERT INTO teams (teamid, teamname, leagueid, nationid, assetid, raw_json)
                VALUES
                  (1, 'Arsenal', 13, 14, 1, ?),
                  (241, 'FC Barcelona', 53, 45, 241, ?),
                  (770, 'Clube Temporario', 77, 14, 770, ?)
                """,
                (
                    json.dumps({"teamid": 1, "teamname": "Arsenal", "nationid": 14, "assetid": 1}),
                    json.dumps({"teamid": 241, "teamname": "FC Barcelona", "nationid": 45, "assetid": 241}),
                    json.dumps({"teamid": 770, "teamname": "Clube Temporario", "nationid": 14, "assetid": 770}),
                ),
            )
            conn.commit()
        return proj_db, source_db, meta_xml

    @staticmethod
    def _mock_read_table(_db: Path, _meta: Path, table: str) -> dict[str, object]:
        if table == "leagues":
            return {
                "rows": [
                    {"leagueid": 13, "leaguename": "Barclays PL", "countryid": 14, "level": 1},
                    {"leagueid": 53, "leaguename": "Liga BBVA", "countryid": 45, "level": 1},
                    {"leagueid": 77, "leaguename": "Liga Removivel", "countryid": 14, "level": 2},
                ]
            }
        if table == "leagueteamlinks":
            return {
                "rows": [
                    {"leagueid": 13, "teamid": 1, "artificialkey": 10},
                    {"leagueid": 53, "teamid": 241, "artificialkey": 20},
                    {"leagueid": 77, "teamid": 770, "artificialkey": 30},
                ]
            }
        return {"rows": []}

    def test_create_update_swap_delete_leagues_and_schema_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj_db, _src_db, _meta_xml = self._setup_project(tmp)
            with get_connection(proj_db) as conn:
                created = create_league(
                    conn,
                    {
                        "leaguename": "Super Liga Custom",
                        "leagueabbr": "SLC",
                        "nationid": 45,
                        "level": 2,
                    },
                )
                custom_id = created["leagueid"]
                update_league(conn, 13, {"leaguename": "Premier League Editada", "level": 1})
                swap_league_ids(conn, 13, 53)
                delete_league(conn, 77)

                with mock.patch("backend.app.services.patcher.read_table", side_effect=self._mock_read_table):
                    plan = build_patch_plan(conn)

            self.assertTrue(plan["validacao"]["ok"], plan["validacao"])
            edits = plan["edits"]

            # Criações/edições/exclusões em leagues filtradas ao XML (sem leagueabbr, com countryid)
            lg_inserts = [e for e in edits if e["table"] == "leagues" and e["op"] == "insert_row"]
            self.assertEqual(len(lg_inserts), 1)
            self.assertEqual(lg_inserts[0]["values"]["leagueid"], custom_id)
            self.assertEqual(lg_inserts[0]["values"]["countryid"], 45)
            self.assertNotIn("leagueabbr", lg_inserts[0]["values"])
            self.assertIn("leaguetimeslice", lg_inserts[0]["values"])

            lg_updates = {
                e["key"]["leagueid"]: e["values"]
                for e in edits
                if e["table"] == "leagues" and e["op"] == "update_row"
            }
            self.assertIn(13, lg_updates)
            self.assertIn(53, lg_updates)
            self.assertEqual(lg_updates[13]["leaguename"], "Liga BBVA")
            self.assertEqual(lg_updates[53]["leaguename"], "Premier League Editada")
            self.assertNotIn("leagueabbr", lg_updates[13])

            lg_deletes = [e for e in edits if e["table"] == "leagues" and e["op"] == "delete_row"]
            self.assertEqual(lg_deletes, [{"op": "delete_row", "table": "leagues", "key": {"leagueid": 77}}])

            # Teams não pode incluir `leagueid` pois o XML real de `teams` não tem essa coluna
            team_updates = [e for e in edits if e["table"] == "teams"]
            self.assertTrue(len(team_updates) >= 3)
            for te in team_updates:
                self.assertNotIn("leagueid", te["values"])

            # Vínculos leagueteamlinks sincronizados para os clubes trocados e liga excluída
            ltl_ops = [e for e in edits if e["table"] == "leagueteamlinks"]
            ltl_deletes = [e["key"] for e in ltl_ops if e["op"] == "delete_row"]
            ltl_inserts = [e["values"] for e in ltl_ops if e["op"] == "insert_row"]
            self.assertIn({"leagueid": 77, "teamid": 770}, ltl_deletes)
            self.assertIn({"leagueid": 13, "teamid": 1}, ltl_deletes)
            self.assertIn({"leagueid": 53, "teamid": 241}, ltl_deletes)
            self.assertTrue(any(v["leagueid"] == 53 and v["teamid"] == 1 for v in ltl_inserts))
            self.assertTrue(any(v["leagueid"] == 13 and v["teamid"] == 241 for v in ltl_inserts))

            resumo = plan["resumo"]
            self.assertEqual(resumo["ligas_criadas"], 1)
            self.assertEqual(resumo["ligas_editadas"], 2)
            self.assertEqual(resumo["ligas_excluidas"], 1)
            self.assertEqual(resumo["ligas_modificadas"], 4)
            self.assertGreaterEqual(resumo["vinculos_liga_alterados"], 5)

    def test_custom_league_after_patch_emits_update_on_next_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj_db, _src_db, _meta_xml = self._setup_project(tmp)
            with get_connection(proj_db) as conn:
                created = create_league(conn, {"leaguename": "Liga Nova", "nationid": 14, "level": 1})
                cid = created["leagueid"]

                with mock.patch("backend.app.services.patcher.read_table", side_effect=self._mock_read_table):
                    first_plan = build_patch_plan(conn)
                self.assertEqual(
                    [e["op"] for e in first_plan["edits"] if e["table"] == "leagues"],
                    ["insert_row"],
                )

                _mark_exported_clean(conn, "hash-after-patch", None)
                conn.commit()

                with mock.patch("backend.app.services.patcher.read_table", side_effect=self._mock_read_table):
                    clean_plan = build_patch_plan(conn)
                self.assertEqual(clean_plan["resumo"]["ligas_modificadas"], 0)
                self.assertEqual(clean_plan["edits"], [])

                update_league(conn, cid, {"leaguename": "Liga Nova Renomeada", "level": 3})
                with mock.patch("backend.app.services.patcher.read_table", side_effect=self._mock_read_table):
                    second_plan = build_patch_plan(conn)
                second_lg_ops = [e for e in second_plan["edits"] if e["table"] == "leagues"]
                self.assertEqual(len(second_lg_ops), 1)
                self.assertEqual(second_lg_ops[0]["op"], "update_row")
                self.assertEqual(second_lg_ops[0]["key"], {"leagueid": cid})
                self.assertEqual(second_lg_ops[0]["values"]["leaguename"], "Liga Nova Renomeada")
                self.assertEqual(second_lg_ops[0]["values"]["level"], 3)

    def test_league_png_logo_only_tracks_pending_logos_without_db_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj_db, _src_db, _meta_xml = self._setup_project(tmp)
            with get_connection(proj_db) as conn:
                set_league_logo(conn, "proj1", 13, "main", "13_main.png")
                with mock.patch("backend.app.services.patcher.read_table", side_effect=self._mock_read_table):
                    plan = build_patch_plan(conn)
                self.assertEqual(plan["resumo"]["ligas_modificadas"], 0)
                self.assertEqual(plan["resumo"]["logos_pendentes"], 1)
                self.assertEqual(plan["edits"], [])

                clear_league_logo(conn, 13, "main")
                with mock.patch("backend.app.services.patcher.read_table", side_effect=self._mock_read_table):
                    plan_after = build_patch_plan(conn)
                self.assertEqual(plan_after["resumo"]["logos_pendentes"], 0)

    def test_validator_flags_invalid_league_and_orphan_team_leagueid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj_db, _src_db, _meta_xml = self._setup_project(tmp)
            with get_connection(proj_db) as conn:
                conn.execute("UPDATE leagues SET level = 25 WHERE leagueid = 13")
                conn.execute("UPDATE teams SET leagueid = 99999 WHERE teamid = 241")
                conn.commit()
                rep = validate_project(conn)
            codes = {e["codigo"] for e in rep["erros"]}
            self.assertFalse(rep["ok"])
            self.assertIn("LIGA_INVALIDA", codes)
            self.assertIn("LEAGUE_REFERENCIA_QUEBRADA", codes)


if __name__ == "__main__":
    unittest.main()
