"""Testes unitários para Estádios, Treinadores e Formações/Táticas (world_service + Patcher)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.app.db.init_db import get_connection, init_project_db
from backend.app.services.clubs_service import ensure_club_tables
from backend.app.services.patcher import _mark_exported_clean, build_patch_plan
from backend.app.services.world_service import (
    TACTIC_FIELDS,
    WorldServiceError,
    assign_stadium_to_club,
    create_formation,
    create_manager,
    create_stadium,
    ensure_world_tables,
    list_formations,
    list_managers,
    list_stadiums,
    sync_world_from_t3db,
    update_formation,
    update_manager,
    update_stadium,
)


def _build_mock_meta_xml() -> str:
    fm_fields = [
        '<field name="formationid" type="DBOFIELDTYPE_INTEGER" key="1" />',
        '<field name="formationname" type="DBOFIELDTYPE_STRING" />',
        '<field name="teamid" type="DBOFIELDTYPE_INTEGER" />',
    ]
    for k in TACTIC_FIELDS:
        fm_fields.append(f'<field name="{k}" type="DBOFIELDTYPE_INTEGER" rangelow="1" rangehigh="100" />')
    for i in range(11):
        fm_fields.append(f'<field name="offset{i}x" type="DBOFIELDTYPE_REAL" />')
        fm_fields.append(f'<field name="offset{i}y" type="DBOFIELDTYPE_REAL" />')
        fm_fields.append(f'<field name="position{i}" type="DBOFIELDTYPE_INTEGER" rangelow="0" rangehigh="27" />')

    return (
        "<database>"
        '<table name="stadiums">'
        '<field name="stadiumid" type="DBOFIELDTYPE_INTEGER" key="1" />'
        '<field name="name" type="DBOFIELDTYPE_STRING" />'
        '<field name="capacity" type="DBOFIELDTYPE_INTEGER" />'
        '<field name="countrycode" type="DBOFIELDTYPE_INTEGER" />'
        '<field name="yearbuilt" type="DBOFIELDTYPE_INTEGER" />'
        "</table>"
        '<table name="managers">'
        '<field name="managerid" type="DBOFIELDTYPE_INTEGER" key="1" />'
        '<field name="firstname" type="DBOFIELDTYPE_STRING" />'
        '<field name="surname" type="DBOFIELDTYPE_STRING" />'
        '<field name="commonname" type="DBOFIELDTYPE_STRING" />'
        '<field name="nationality" type="DBOFIELDTYPE_INTEGER" />'
        '<field name="teamid" type="DBOFIELDTYPE_INTEGER" />'
        '<field name="headassetid" type="DBOFIELDTYPE_INTEGER" />'
        '<field name="suitcode" type="DBOFIELDTYPE_INTEGER" />'
        '<field name="skintypecode" type="DBOFIELDTYPE_INTEGER" />'
        "</table>"
        '<table name="formations">'
        + "".join(fm_fields)
        + "</table>"
        '<table name="teams">'
        '<field name="teamid" type="DBOFIELDTYPE_INTEGER" key="1" />'
        '<field name="teamname" type="DBOFIELDTYPE_STRING" />'
        '<field name="teamnameabbr" type="DBOFIELDTYPE_STRING" />'
        '<field name="leagueid" type="DBOFIELDTYPE_INTEGER" />'
        '<field name="nationid" type="DBOFIELDTYPE_INTEGER" />'
        '<field name="assetid" type="DBOFIELDTYPE_INTEGER" />'
        '<field name="homestadium" type="DBOFIELDTYPE_INTEGER" />'
        "</table>"
        "</database>"
    )


class TestWorldService(unittest.TestCase):
    def _setup_project(self, tmpdir: str) -> Path:
        root = Path(tmpdir)
        db_dir = root / "Game" / "data" / "db"
        db_dir.mkdir(parents=True, exist_ok=True)
        source_db = db_dir / "fifa_ng_db.db"
        source_db.write_bytes(b"mock-db")
        meta_xml = db_dir / "fifa_ng_db-meta.xml"
        meta_xml.write_text(_build_mock_meta_xml(), encoding="utf-8")

        proj_db = root / "project.sqlite"
        init_project_db(
            project_db_path=proj_db,
            project_name="Teste World",
            fifa_install_path=root,
            source_db_path=source_db,
            source_meta_xml=meta_xml,
        )
        with get_connection(proj_db) as conn:
            ensure_club_tables(conn)
            ensure_world_tables(conn)
            conn.execute("INSERT OR IGNORE INTO nations (nationid, nationname) VALUES (54, 'Brasil')")
            conn.execute(
                """
                INSERT OR REPLACE INTO leagues
                    (leagueid, leaguename, leagueabbr, nationid, level, is_custom, is_modified, raw_json)
                VALUES (7, 'Liga do Brasil', 'BRA', 54, 1, 0, 0, '{}')
                """
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO teams
                    (teamid, teamname, teamnameabbr, leagueid, nationid, assetid, homestadium, raw_json)
                VALUES (1043, 'Flamengo', 'FLA', 7, 54, 1043, 1, '{}')
                """
            )
            conn.commit()
        return proj_db

    def test_stadium_crud_and_club_assignment(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            proj_db = self._setup_project(tmpdir)
            with get_connection(proj_db) as conn:
                with self.assertRaises(WorldServiceError):
                    create_stadium(conn, {"name": "   "})

                created = create_stadium(
                    conn,
                    {"name": "Maracanã", "capacity": 78838, "nationid": 54, "yearbuilt": 1950},
                )
                sid = created["stadiumid"]
                self.assertTrue(created["is_custom"])
                self.assertTrue(created["is_modified"])

                updated = update_stadium(conn, sid, {"capacity": 79000, "name": "Estádio do Maracanã"})
                self.assertEqual(updated["capacity"], 79000)

                assign = assign_stadium_to_club(conn, sid, 1043)
                self.assertEqual(assign["teamid"], 1043)

                team = conn.execute("SELECT homestadium, raw_json FROM teams WHERE teamid = 1043").fetchone()
                self.assertEqual(int(team["homestadium"]), sid)
                self.assertTrue(json.loads(team["raw_json"]).get("is_modified"))

                listed = list_stadiums(conn, search="Maracanã")
                self.assertEqual(len(listed), 1)
                self.assertEqual(listed[0]["total_clubes"], 1)
                self.assertEqual(listed[0]["nationname"], "Brasil")

    def test_manager_crud(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            proj_db = self._setup_project(tmpdir)
            with get_connection(proj_db) as conn:
                with self.assertRaises(WorldServiceError):
                    create_manager(conn, {"firstname": "", "surname": "", "commonname": ""})

                created = create_manager(
                    conn,
                    {
                        "firstname": "Jorge",
                        "surname": "Jesus",
                        "nationality": 54,
                        "teamid": 1043,
                        "suitcode": 3,
                        "skintypecode": 2,
                    },
                )
                mid = created["managerid"]
                self.assertEqual(created["teamid"], 1043)

                updated = update_manager(conn, mid, {"commonname": "Mister", "suitcode": 99})
                self.assertEqual(updated["commonname"], "Mister")
                self.assertEqual(updated["suitcode"], 50)

                listed = list_managers(conn, search="Mister")
                self.assertEqual(len(listed), 1)
                self.assertEqual(listed[0]["teamname"], "Flamengo")

    def test_formation_normalization_and_tactics_clamping(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            proj_db = self._setup_project(tmpdir)
            with get_connection(proj_db) as conn:
                raw_positions = [
                    {"slot": i, "position": 99 if i == 10 else i, "x": -0.5 if i == 0 else 1.5 if i == 10 else 0.4, "y": -1 if i == 0 else 2 if i == 10 else 0.5}
                    for i in range(11)
                ]
                created = create_formation(
                    conn,
                    {
                        "formationname": "4-2-3-1 Pressão",
                        "teamid": 1043,
                        "positions": raw_positions,
                        "buildupspeed": 150,
                        "defencepressure": -10,
                    },
                )
                fid = created["formationid"]
                self.assertEqual(len(created["positions"]), 11)
                self.assertEqual(created["positions"][0]["x"], 0.03)
                self.assertEqual(created["positions"][0]["y"], 0.04)
                self.assertEqual(created["positions"][10]["x"], 0.97)
                self.assertEqual(created["positions"][10]["y"], 0.96)
                self.assertEqual(created["positions"][10]["position"], 27)
                self.assertEqual(created["buildupspeed"], 100)
                self.assertEqual(created["defencepressure"], 1)

                updated = update_formation(conn, fid, {"builduppassing": 77, "formationname": "4-2-3-1 Ofensivo"})
                self.assertEqual(updated["builduppassing"], 77)
                self.assertEqual(len(updated["positions"]), 11)

                listed = list_formations(conn, search="Ofensivo")
                self.assertEqual(len(listed), 1)
                self.assertEqual(listed[0]["teamname"], "Flamengo")

    def test_patch_plan_insert_clean_and_update(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            proj_db = self._setup_project(tmpdir)
            with get_connection(proj_db) as conn:
                st = create_stadium(conn, {"name": "Arena Nova", "capacity": 45000, "nationid": 54, "yearbuilt": 2020})
                mg = create_manager(conn, {"firstname": "Abel", "surname": "Ferreira", "teamid": 1043})
                fm = create_formation(conn, {"formationname": "3-5-2 Rápido", "teamid": 1043, "buildupspeed": 80})

                plan1 = build_patch_plan(conn, project_id="proj_world")
                self.assertEqual(plan1["resumo"]["estadios_modificados"], 1)
                self.assertEqual(plan1["resumo"]["treinadores_modificados"], 1)
                self.assertEqual(plan1["resumo"]["formacoes_modificadas"], 1)

                ops_by_table = {e["table"]: e["op"] for e in plan1["edits"] if e["table"] in ("stadiums", "managers", "formations")}
                self.assertEqual(
                    ops_by_table,
                    {"stadiums": "insert_row", "managers": "insert_row", "formations": "insert_row"},
                )

                # Simula conclusão do patch -> limpa flags e grava patched_to_db
                _mark_exported_clean(conn, "fakehash", None)

                for tbl, pk, eid in (
                    ("stadiums", "stadiumid", st["stadiumid"]),
                    ("managers", "managerid", mg["managerid"]),
                    ("formations", "formationid", fm["formationid"]),
                ):
                    row = conn.execute(f"SELECT is_modified, raw_json FROM {tbl} WHERE {pk} = ?", (eid,)).fetchone()
                    self.assertEqual(int(row["is_modified"]), 0)
                    self.assertTrue(json.loads(row["raw_json"]).get("patched_to_db"))

                # Segunda rodada de edições -> deve gerar update_row
                update_stadium(conn, st["stadiumid"], {"capacity": 48000})
                update_manager(conn, mg["managerid"], {"suitcode": 4})
                update_formation(conn, fm["formationid"], {"defenceaggression": 72})

                plan2 = build_patch_plan(conn, project_id="proj_world")
                ops_by_table_2 = {e["table"]: e["op"] for e in plan2["edits"] if e["table"] in ("stadiums", "managers", "formations")}
                self.assertEqual(
                    ops_by_table_2,
                    {"stadiums": "update_row", "managers": "update_row", "formations": "update_row"},
                )

    def test_sync_world_from_t3db(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            proj_db = self._setup_project(tmpdir)
            tables = {
                "stadiums": {"rows": [{"stadiumid": 10, "name": "Old Trafford", "capacity": 75731, "countrycode": 14, "yearbuilt": 1910}]},
                "managers": {"rows": [{"managerid": 100, "firstname": "Carlo", "surname": "Ancelotti", "nationality": 27, "teamid": 243}]},
                "formations": {"rows": [{"formationid": 20, "formationname": "4-3-3", "buildupspeed": 65, "offset0x": 0.05, "offset0y": 0.5, "position0": 0}]},
            }
            with get_connection(proj_db) as conn:
                with mock.patch(
                    "backend.app.services.world_service.read_table",
                    side_effect=lambda _db, _meta, name: tables[name],
                ):
                    res = sync_world_from_t3db(conn, force=False)
                self.assertTrue(res["ok"])
                self.assertEqual(res["stadiums"], 1)
                self.assertEqual(res["managers"], 1)
                self.assertEqual(res["formations"], 1)


if __name__ == "__main__":
    unittest.main()
