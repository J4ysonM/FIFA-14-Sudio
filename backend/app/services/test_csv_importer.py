"""Testes unitários para o importador CSV em massa e commit de geração procedural."""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path

from backend.app.db.init_db import get_connection, init_project_db
from backend.app.services.csv_importer import (
    commit_generated_batch,
    import_csv,
    preview_csv,
)
from backend.app.services.player_generator import generate_batch


class TestCsvImporter(unittest.TestCase):
    def _create_temp_db(self, tmpdir: str) -> Path:
        db = Path(tmpdir) / "proj.sqlite"
        init_project_db(
            project_db_path=db,
            project_name="Teste CSV",
            fifa_install_path=Path("."),
            source_db_path=Path("nao_existe.db"),
            source_meta_xml=Path("nao_existe.xml"),
        )
        return db

    def test_preview_nao_grava(self) -> None:
        csv_data = (
            "Nome;Sobrenome;Nacionalidade;Posicao;Overall;Altura;Peso;Pe\n"
            "Lucas;Silva;Brasil;25;74;178;73;1\n"
            "Pedro;Costa;Brasil;0;80;190;84;2\n"
        ).encode("utf-8")
        mapping = {
            "Nome": "firstname",
            "Sobrenome": "lastname",
            "Nacionalidade": "nacionalidade",
            "Posicao": "preferredposition1",
            "Overall": "overallrating",
            "Altura": "height",
            "Peso": "weight",
            "Pe": "preferredfoot",
        }
        with tempfile.TemporaryDirectory() as tmp:
            db = self._create_temp_db(tmp)
            with get_connection(db) as conn:
                res = preview_csv(csv_data, mapping, conn)
                self.assertEqual(res["total_linhas"], 2)
                self.assertEqual(res["delimitador"], ";")
                self.assertEqual(len(res["preview"]), 2)
                self.assertEqual(res["erros"], [])
                count = conn.execute("SELECT COUNT(*) FROM players").fetchone()[0]
                self.assertEqual(count, 0)

    def test_import_csv_com_erros_parciais_e_audit_log(self) -> None:
        csv_data = (
            "Nome,Sobrenome,Overall,Altura,Peso,Posicao,Pe\n"
            "Rafael,Souza,75,180,74,25,1\n"
            "Erro,Altura,70,250,74,25,1\n"
            "Diego,Mendes,,177,70,18,2\n"
            ",,,,,,,,\n"
        ).encode("latin-1")
        mapping = {
            "Nome": "firstname",
            "Sobrenome": "lastname",
            "Overall": "overallrating",
            "Altura": "height",
            "Peso": "weight",
            "Posicao": "preferredposition1",
            "Pe": "preferredfoot",
        }
        with tempfile.TemporaryDirectory() as tmp:
            db = self._create_temp_db(tmp)
            with get_connection(db) as conn:
                res = import_csv(csv_data, mapping, conn)
                self.assertEqual(res["total_linhas"], 4)
                self.assertEqual(res["criados"], 2)
                self.assertEqual(res["ignorados"], 2)
                self.assertTrue(any(e["campo"] == "height" for e in res["erros"]))

                rows = conn.execute(
                    "SELECT playerid, is_custom, is_modified, raw_json FROM players ORDER BY playerid"
                ).fetchall()
                self.assertEqual(len(rows), 2)
                self.assertEqual(rows[0]["playerid"], 250000)
                self.assertEqual(rows[1]["playerid"], 250001)
                self.assertEqual(rows[0]["is_custom"], 1)
                self.assertEqual(rows[0]["is_modified"], 1)
                self.assertEqual(json.loads(rows[0]["raw_json"])["created_by"], "csv_import")

                logs = conn.execute(
                    "SELECT COUNT(*) FROM audit_log WHERE action = 'criacao_jogador_csv'"
                ).fetchone()[0]
                self.assertEqual(logs, 2)

    def test_import_500_linhas_rapido(self) -> None:
        header = "Nome,Sobrenome,Posicao,Overall\n"
        lines = [f"Jogador{i},Sobrenome{i % 20},25,{65 + (i % 20)}" for i in range(500)]
        csv_bytes = (header + "\n".join(lines)).encode("utf-8")
        mapping = {
            "Nome": "firstname",
            "Sobrenome": "lastname",
            "Posicao": "preferredposition1",
            "Overall": "overallrating",
        }
        with tempfile.TemporaryDirectory() as tmp:
            db = self._create_temp_db(tmp)
            with get_connection(db) as conn:
                t0 = time.perf_counter()
                res = import_csv(csv_bytes, mapping, conn)
                elapsed = time.perf_counter() - t0
                self.assertEqual(res["criados"], 500)
                self.assertEqual(res["ignorados"], 0)
                self.assertLess(elapsed, 5.0)

    def test_commit_generated_batch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = self._create_temp_db(tmp)
            with get_connection(db) as conn:
                batch = generate_batch(5, {"promessa": 60, "rotacao": 20, "estrela": 20}, seed=11)
                res = commit_generated_batch(batch, conn)
                self.assertEqual(res["criados"], 5)
                self.assertEqual(len(res["playerids"]), 5)
                logs = conn.execute(
                    "SELECT COUNT(*) FROM audit_log WHERE action = 'criacao_jogador_procedural'"
                ).fetchone()[0]
                self.assertEqual(logs, 5)


if __name__ == "__main__":
    unittest.main()
