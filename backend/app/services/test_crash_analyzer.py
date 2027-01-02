"""Testes unitários para o analisador de logs de crash e diagnóstico do Modo Carreira."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from backend.app.db.init_db import get_connection, init_project_db
from backend.app.services.clubs_service import ensure_club_tables
from backend.app.services.crash_analyzer import (
    EA_EPOCH_DATE,
    _compute_career_health,
    analyze_crash_and_career,
    apply_career_auto_fixes,
    discover_crash_logs,
    extract_text_from_log_bytes,
)
from backend.app.services.history_service import undo_last


def _ea_days(year: int, month: int, day: int) -> int:
    return (date(year, month, day) - EA_EPOCH_DATE).days


class TestCrashAnalyzer(unittest.TestCase):
    def _create_temp_db(self, tmpdir: str) -> tuple[Path, sqlite3.Connection]:
        root = Path(tmpdir)
        source_db = root / "fifa_ng_db.db"
        source_db.write_bytes(b"mock-db-bytes")
        meta_xml = root / "fifa_ng_db-meta.xml"
        meta_xml.write_text("<database />", encoding="utf-8")
        db_path = root / "project.sqlite"
        init_project_db(
            project_db_path=db_path,
            project_name="Teste Carreira",
            fifa_install_path=root,
            source_db_path=source_db,
            source_meta_xml=meta_xml,
        )
        conn = get_connection(db_path)
        ensure_club_tables(conn)
        return db_path, conn

    def _seed_healthy_db(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            "INSERT OR IGNORE INTO nations (nationid, nationname) VALUES (45, 'Espanha')"
        )
        conn.execute(
            "INSERT OR IGNORE INTO playernames (nameid, name, commentaryid) VALUES (10, 'Carlos', 0)"
        )
        conn.execute(
            "INSERT OR IGNORE INTO playernames (nameid, name, commentaryid) VALUES (11, 'Silva', 0)"
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO leagues
                (leagueid, leaguename, leagueabbr, nationid, level, is_custom, is_modified, raw_json)
            VALUES (53, 'La Liga', 'BBVA', 45, 1, 0, 0, ?)
            """,
            (json.dumps({"leagueid": 53, "leaguename": "La Liga", "countryid": 45, "level": 1}),),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO teams
                (teamid, teamname, leagueid, nationid, assetid, raw_json)
            VALUES (241, 'FC Barcelona', 53, 45, 241, ?)
            """,
            (json.dumps({"teamid": 241, "teamname": "FC Barcelona", "leagueid": 53, "nationid": 45}),),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO teams
                (teamid, teamname, leagueid, nationid, assetid, raw_json)
            VALUES (243, 'Real Madrid', 53, 45, 243, ?)
            """,
            (json.dumps({"teamid": 243, "teamname": "Real Madrid", "leagueid": 53, "nationid": 45}),),
        )
        bdate_25yo = _ea_days(1988, 5, 15)
        for team_id, base_pid in ((241, 1001), (243, 2001)):
            for idx in range(16):
                pid = base_pid + idx
                pos = 0 if idx == 0 else 14
                conn.execute(
                    """
                    INSERT OR REPLACE INTO players
                        (playerid, firstnameid, lastnameid, commonnameid, playerjerseynameid,
                         birthdate, nationality, overallrating, potential, preferredposition1,
                         preferredfoot, weakfootabilitytypecode, skillmoves, height, weight,
                         contractvaliduntil, is_custom, is_modified, raw_json)
                    VALUES (?, 10, 11, 0, 11, ?, 45, 80, 84, ?, 1, 3, 3, 180, 75, 2016, 0, 0, '{}')
                    """,
                    (pid, bdate_25yo, pos),
                )
                conn.execute(
                    """
                    INSERT OR REPLACE INTO teamplayerlinks
                        (teamid, playerid, position, jerseynumber, is_captain, raw_json)
                    VALUES (?, ?, ?, ?, ?, '{}')
                    """,
                    (team_id, pid, pos, idx + 1, 1 if idx == 1 else 0),
                )
        conn.commit()

    def test_extract_text_from_utf8_and_minidump(self) -> None:
        txt = extract_text_from_log_bytes("Erro 0xC0000005 em July 1".encode("utf-8"))
        self.assertIn("0xC0000005", txt)
        self.assertIn("July 1", txt)

        payload_utf16 = (
            "FIFACrashDump\x00"
            "Exception 0xC0000005 reading location\x00"
            "kit_241_0_0.rx3\x00"
            "playerid=999999\x00"
        ).encode("utf-16le")
        dump_bytes = b"MDMP\x93\xa7\x00\x00" + b"\x00" * 64 + payload_utf16
        extracted = extract_text_from_log_bytes(dump_bytes)
        self.assertIn("FIFACrashDump", extracted)
        self.assertIn("0xC0000005", extracted)
        self.assertIn("kit_241_0_0.rx3", extracted)
        self.assertIn("playerid=999999", extracted)

    def test_analyze_crash_signatures_and_cross_check_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            _db_path, conn = self._create_temp_db(tmpdir)
            try:
                self._seed_healthy_db(conn)
                sample_log = (
                    "FIFACrashDump_2014\n"
                    "Fatal Exception 0xC0000005 Access Violation on July 1 season rollover\n"
                    "Loading data/sceneassets/kit/kit_241_0_0.rx3\n"
                    "playerid=1001 playerid=999999 teamid=241 leagueid=53 leagueid=7777\n"
                )
                with mock.patch(
                    "backend.app.services.crash_analyzer.detect_documents_fifa_dir",
                    return_value=None,
                ):
                    res = analyze_crash_and_career(
                        conn,
                        log_text=sample_log,
                        log_name="FIFACrashDump_test.dmp",
                        log_origin="upload",
                        studio_data_dir=Path(tmpdir) / "studio",
                    )

                codes = {d["codigo"] for d in res["diagnosticos"]}
                self.assertIn("LOG_JULY_1_ROLLOVER", codes)
                self.assertIn("LOG_ACCESS_VIOLATION", codes)
                self.assertIn("LOG_GFX_RX3_DDS", codes)
                self.assertIn("LOG_IDS_AUSENTES_PROJETO", codes)
                self.assertEqual(res["resumo"]["risco_geral"], "critico")
                self.assertIsNotNone(res["log_analisado"])
                self.assertIn("0xc0000005", res["log_analisado"]["codigos_erro"])

                cited_map = {
                    (c["tipo"], c["id"]): c["encontrado_no_projeto"]
                    for c in res["ids_citados_no_log"]
                }
                self.assertTrue(cited_map[("playerid", 1001)])
                self.assertFalse(cited_map[("playerid", 999999)])
                self.assertTrue(cited_map[("teamid", 241)])
                self.assertTrue(cited_map[("leagueid", 53)])
                self.assertFalse(cited_map[("leagueid", 7777)])
            finally:
                conn.close()

    def test_career_health_detects_all_common_risks(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            _db_path, conn = self._create_temp_db(tmpdir)
            try:
                self._seed_healthy_db(conn)
                # 1. Jogador com ID fora da faixa e contrato inválido
                conn.execute(
                    """
                    INSERT INTO players
                        (playerid, firstnameid, lastnameid, commonnameid, playerjerseynameid,
                         birthdate, nationality, overallrating, potential, preferredposition1,
                         preferredfoot, weakfootabilitytypecode, skillmoves, height, weight,
                         contractvaliduntil, is_custom, is_modified, raw_json)
                    VALUES (555555, 10, 11, 0, 11, ?, 45, 70, 75, 14, 1, 3, 3, 180, 75, 2005, 1, 0, '{}')
                    """,
                    (_ea_days(1990, 1, 1),),
                )
                # 2. Jogador em múltiplos clubes (bug de 1 de julho)
                conn.execute(
                    """
                    INSERT INTO teamplayerlinks
                        (teamid, playerid, position, jerseynumber, is_captain, raw_json)
                    VALUES (243, 1001, 14, 99, 0, '{}')
                    """
                )
                # 3. Liga inválida (nível 25)
                conn.execute(
                    """
                    INSERT INTO leagues (leagueid, leaguename, leagueabbr, nationid, level, is_custom, is_modified, raw_json)
                    VALUES (999, 'Liga Quebrada', 'LQ', 45, 25, 1, 0, '{}')
                    """
                )
                # 4. Clube apontando para liga inexistente, elenco curto e sem goleiro
                conn.execute(
                    """
                    INSERT INTO teams
                        (teamid, teamname, leagueid, nationid, assetid, raw_json)
                    VALUES (900, 'Clube Orfao', 8888, 45, 900, '{}')
                    """
                )
                conn.execute(
                    """
                    INSERT INTO teamplayerlinks
                        (teamid, playerid, position, jerseynumber, is_captain, raw_json)
                    VALUES (900, 555555, 14, 10, 0, '{}')
                    """
                )
                # 5. Histórico com exclusão de liga (risco compdata)
                conn.execute(
                    """
                    INSERT INTO audit_log (action, entity_type, entity_id, message, created_at)
                    VALUES ('exclusao_liga', 'league', 19, 'Liga removida', '2026-01-01T00:00:00')
                    """
                )
                conn.commit()

                with mock.patch(
                    "backend.app.services.crash_analyzer.detect_documents_fifa_dir",
                    return_value=None,
                ):
                    diags, _checks_ok = _compute_career_health(conn)

                codes = {d["codigo"] for d in diags}
                expected = {
                    "PLAYER_ID_FAIXA_INVALIDA",
                    "CONTRATO_INVALIDO_JULHO",
                    "JOGADOR_MULTIPLOS_CLUBES",
                    "LIGA_ID_OU_NIVEL_INVALIDO",
                    "CLUBE_LIGA_INEXISTENTE",
                    "ELENCO_MUITO_CURTO",
                    "CLUBE_SEM_GOLEIRO",
                    "COMPDATA_DESALINHADO_HISTORICO",
                }
                self.assertTrue(expected.issubset(codes), f"Faltaram códigos: {expected - codes}")
            finally:
                conn.close()

    def test_healthy_db_returns_low_risk_and_discovers_logs(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            _db_path, conn = self._create_temp_db(tmpdir)
            try:
                self._seed_healthy_db(conn)
                dump_file = Path(tmpdir) / "FIFACrashDump_2026.dmp"
                dump_file.write_bytes(b"MDMP" + b"\x00" * 32)
                studio_dir = Path(tmpdir) / "studio"
                studio_dir.mkdir(parents=True, exist_ok=True)
                studio_log = studio_dir / "studio_errors.log"
                studio_log.write_text("ok", encoding="utf-8")

                with mock.patch(
                    "backend.app.services.crash_analyzer.detect_documents_fifa_dir",
                    return_value=None,
                ):
                    detected = discover_crash_logs(conn, studio_data_dir=studio_dir)
                    names = {d["nome"] for d in detected}
                    self.assertIn("FIFACrashDump_2026.dmp", names)
                    self.assertIn("studio_errors.log", names)

                    res = analyze_crash_and_career(conn, studio_data_dir=studio_dir)

                self.assertEqual(res["resumo"]["risco_geral"], "baixo")
                self.assertEqual(res["resumo"]["criticos"], 0)
                self.assertEqual(res["resumo"]["avisos"], 0)
                self.assertGreaterEqual(res["resumo"]["checagens_ok"], 8)
                self.assertEqual(res["resumo"]["arquivos_log_encontrados"], 2)
            finally:
                conn.close()

    def test_auto_fix_resolves_fixable_issues_and_supports_undo(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            _db_path, conn = self._create_temp_db(tmpdir)
            try:
                self._seed_healthy_db(conn)
                # Contrato inválido + idade extrema no jogador 1002
                conn.execute(
                    "UPDATE players SET contractvaliduntil = 2005, birthdate = ? WHERE playerid = 1002",
                    (_ea_days(2005, 1, 1),),
                )
                # Jogador 1003 em dois clubes + camisa duplicada no clube 243
                conn.execute(
                    """
                    INSERT INTO teamplayerlinks (teamid, playerid, position, jerseynumber, is_captain, raw_json)
                    VALUES (243, 1003, 14, 1, 0, '{}')
                    """
                )
                # Liga com nível 25 e nome vazio
                conn.execute(
                    """
                    INSERT INTO leagues (leagueid, leaguename, leagueabbr, nationid, level, is_custom, is_modified, raw_json)
                    VALUES (999, '   ', 'LQ', 45, 25, 1, 0, '{}')
                    """
                )
                # Clube apontando para liga inexistente (8888)
                conn.execute(
                    """
                    INSERT INTO teams (teamid, teamname, leagueid, nationid, assetid, raw_json)
                    VALUES (900, 'Clube Orfao', 8888, 45, 900, '{}')
                    """
                )
                # Remove goleiro do clube 241
                conn.execute("UPDATE players SET preferredposition1 = 14 WHERE playerid = 1001")
                conn.commit()

                with mock.patch(
                    "backend.app.services.crash_analyzer.detect_documents_fifa_dir",
                    return_value=None,
                ):
                    before = analyze_crash_and_career(conn, studio_data_dir=Path(tmpdir) / "studio")
                    before_codes = {d["codigo"] for d in before["diagnosticos"]}
                    self.assertIn("CONTRATO_INVALIDO_JULHO", before_codes)
                    self.assertIn("IDADE_EXTREMA_CARREIRA", before_codes)
                    self.assertIn("JOGADOR_MULTIPLOS_CLUBES", before_codes)
                    self.assertIn("CAMISA_DUPLICADA_CLUBE", before_codes)
                    self.assertIn("LIGA_ID_OU_NIVEL_INVALIDO", before_codes)
                    self.assertIn("CLUBE_LIGA_INEXISTENTE", before_codes)
                    self.assertIn("CLUBE_SEM_GOLEIRO", before_codes)
                    self.assertGreaterEqual(before["resumo"]["corrigiveis"], 7)

                    fix_res = apply_career_auto_fixes(conn, studio_data_dir=Path(tmpdir) / "studio")
                    self.assertGreater(fix_res["total_alteracoes"], 0)
                    self.assertIsNotNone(fix_res["undo_id"])

                    after_codes = {d["codigo"] for d in fix_res["analise"]["diagnosticos"]}
                    for code in (
                        "CONTRATO_INVALIDO_JULHO",
                        "IDADE_EXTREMA_CARREIRA",
                        "JOGADOR_MULTIPLOS_CLUBES",
                        "CAMISA_DUPLICADA_CLUBE",
                        "LIGA_ID_OU_NIVEL_INVALIDO",
                        "CLUBE_LIGA_INEXISTENTE",
                        "CLUBE_SEM_GOLEIRO",
                    ):
                        self.assertNotIn(code, after_codes, f"{code} deveria ter sido corrigido")

                    # Confirma que jogadores modificados receberam is_modified = 1 e raw_json atualizado
                    p1002 = conn.execute(
                        "SELECT contractvaliduntil, is_modified, raw_json FROM players WHERE playerid = 1002"
                    ).fetchone()
                    self.assertEqual(p1002["contractvaliduntil"], 2016)
                    self.assertEqual(p1002["is_modified"], 1)
                    self.assertEqual(json.loads(p1002["raw_json"])["contractvaliduntil"], 2016)

                    # Reverte tudo via Undo e verifica retorno do estado original
                    undo_res = undo_last(conn)
                    self.assertTrue(undo_res["undone"])
                    reverted = analyze_crash_and_career(conn, studio_data_dir=Path(tmpdir) / "studio")
                    reverted_codes = {d["codigo"] for d in reverted["diagnosticos"]}
                    self.assertIn("CONTRATO_INVALIDO_JULHO", reverted_codes)
                    self.assertIn("JOGADOR_MULTIPLOS_CLUBES", reverted_codes)
                    self.assertIn("CLUBE_SEM_GOLEIRO", reverted_codes)
            finally:
                conn.close()

    def test_auto_fix_targeted_single_code_leaves_others_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            _db_path, conn = self._create_temp_db(tmpdir)
            try:
                self._seed_healthy_db(conn)
                conn.execute("UPDATE players SET contractvaliduntil = 2001 WHERE playerid = 1002")
                conn.execute(
                    """
                    INSERT INTO teamplayerlinks (teamid, playerid, position, jerseynumber, is_captain, raw_json)
                    VALUES (243, 1003, 14, 99, 0, '{}')
                    """
                )
                conn.commit()

                with mock.patch(
                    "backend.app.services.crash_analyzer.detect_documents_fifa_dir",
                    return_value=None,
                ):
                    fix_res = apply_career_auto_fixes(
                        conn,
                        codes=["CONTRATO_INVALIDO_JULHO", "NAO_EXISTE"],
                        studio_data_dir=Path(tmpdir) / "studio",
                    )
                self.assertIn("NAO_EXISTE", fix_res["ignorados"])
                self.assertEqual(fix_res["corrigidos"].get("CONTRATO_INVALIDO_JULHO"), 1)
                after_codes = {d["codigo"] for d in fix_res["analise"]["diagnosticos"]}
                self.assertNotIn("CONTRATO_INVALIDO_JULHO", after_codes)
                self.assertIn("JOGADOR_MULTIPLOS_CLUBES", after_codes)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
