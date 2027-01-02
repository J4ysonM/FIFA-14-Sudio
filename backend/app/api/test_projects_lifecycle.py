"""Testes unitários do ciclo de vida de projetos (listagem, exclusão sem lock e recriação)."""

from __future__ import annotations

import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch


def _ensure_fastapi_test_stubs() -> type[Exception]:
    """Permite rodar o teste com stdlib pura caso fastapi/pydantic não estejam no PATH."""
    try:
        from fastapi import HTTPException  # type: ignore

        return HTTPException
    except ModuleNotFoundError:
        class _HTTPException(Exception):
            def __init__(self, status_code: int, detail: object = None) -> None:
                super().__init__(str(detail))
                self.status_code = status_code
                self.detail = detail

        class _APIRouter:
            def __init__(self, *args: object, **kwargs: object) -> None:
                pass

            def _deco(self, *args: object, **kwargs: object):
                return lambda fn: fn

            get = post = put = patch = delete = _deco

        fastapi_mod = types.ModuleType("fastapi")
        fastapi_mod.APIRouter = _APIRouter  # type: ignore[attr-defined]
        fastapi_mod.Depends = lambda fn=None: fn  # type: ignore[attr-defined]
        fastapi_mod.File = lambda *a, **k: None  # type: ignore[attr-defined]
        fastapi_mod.Form = lambda default=None, **k: default  # type: ignore[attr-defined]
        fastapi_mod.HTTPException = _HTTPException  # type: ignore[attr-defined]
        fastapi_mod.Query = lambda default=None, **k: default  # type: ignore[attr-defined]
        fastapi_mod.UploadFile = object  # type: ignore[attr-defined]

        responses_mod = types.ModuleType("fastapi.responses")
        responses_mod.FileResponse = object  # type: ignore[attr-defined]
        responses_mod.JSONResponse = object  # type: ignore[attr-defined]

        pydantic_mod = types.ModuleType("pydantic")

        class _BaseModel:
            def __init__(self, **kwargs: object) -> None:
                for k, v in kwargs.items():
                    setattr(self, k, v)

        pydantic_mod.BaseModel = _BaseModel  # type: ignore[attr-defined]
        pydantic_mod.Field = lambda default=None, **k: default  # type: ignore[attr-defined]

        sys.modules.setdefault("fastapi", fastapi_mod)
        sys.modules.setdefault("fastapi.responses", responses_mod)
        sys.modules.setdefault("pydantic", pydantic_mod)
        return _HTTPException


HTTPException = _ensure_fastapi_test_stubs()

from backend.app.api import players as players_api  # noqa: E402
from backend.app.db.init_db import get_connection, init_project_db  # noqa: E402


class ProjectLifecycleTests(unittest.TestCase):
    def test_delete_and_recreate_project_cleans_sqlite_wal_and_assets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            projects_dir = Path(tmp) / "projects"
            projects_dir.mkdir(parents=True, exist_ok=True)
            project_id = "meu-fifa14"
            db_path = projects_dir / f"{project_id}.sqlite"
            assets_dir = projects_dir / f"{project_id}_assets"

            init_project_db(
                project_db_path=db_path,
                project_name="Meu FIFA 14",
                fifa_install_path=Path(tmp),
                source_db_path=Path(tmp) / "fifa_ng_db.db",
                source_meta_xml=Path(tmp) / "fifa_ng_db-meta.xml",
            )
            # Garante escrita em WAL e pasta de assets antes de excluir
            conn = get_connection(db_path)
            try:
                conn.execute("PRAGMA wal_autocheckpoint = 0;")
                conn.execute(
                    "INSERT INTO audit_log (action, entity_type, message) VALUES ('teste', 'project', 'ok')"
                )
                conn.commit()
            finally:
                conn.close()

            assets_dir.mkdir(parents=True, exist_ok=True)
            (assets_dir / "escudo.png").write_bytes(b"PNG")
            wal_path = Path(f"{db_path}-wal")
            shm_path = Path(f"{db_path}-shm")

            with patch.object(players_api, "PROJECTS_DIR", projects_dir):
                listed = players_api.list_projects()
                self.assertEqual(len(listed), 1)
                self.assertEqual(listed[0]["id"], project_id)
                self.assertEqual(listed[0]["nome"], "Meu FIFA 14")

                deleted = players_api.delete_project(project_id)
                self.assertTrue(deleted["deleted"])
                self.assertFalse(db_path.exists())
                self.assertFalse(wal_path.exists())
                self.assertFalse(shm_path.exists())
                self.assertFalse(assets_dir.exists())
                self.assertEqual(players_api.list_projects(), [])

                # Recriar imediatamente com o mesmo ID deve funcionar sem resíduos
                init_project_db(
                    project_db_path=db_path,
                    project_name="Meu FIFA 14 Novo",
                    fifa_install_path=Path(tmp),
                    source_db_path=Path(tmp) / "fifa_ng_db.db",
                    source_meta_xml=Path(tmp) / "fifa_ng_db-meta.xml",
                )
                listed_after = players_api.list_projects()
                self.assertEqual(len(listed_after), 1)
                self.assertEqual(listed_after[0]["nome"], "Meu FIFA 14 Novo")

    def test_delete_missing_project_raises_404(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            projects_dir = Path(tmp) / "projects"
            projects_dir.mkdir(parents=True, exist_ok=True)
            with patch.object(players_api, "PROJECTS_DIR", projects_dir):
                with self.assertRaises(HTTPException) as ctx:
                    players_api.delete_project("nao-existe")
                self.assertEqual(ctx.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
