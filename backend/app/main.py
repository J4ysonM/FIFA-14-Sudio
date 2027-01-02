"""Ponto de entrada da API FastAPI do FIFA 14 Studio."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app.api.clubs import router as clubs_router
from backend.app.api.compdata import router as compdata_router
from backend.app.api.history import router as history_router
from backend.app.api.imports import router as imports_router
from backend.app.api.lang import router as lang_router
from backend.app.api.modpack import router as modpack_router
from backend.app.api.patcher import router as patcher_router
from backend.app.api.players import router as players_router
from backend.app.api.system import router as system_router
from backend.app.api.transfers import router as transfers_router
from backend.app.api.world import router as world_router

APP_VERSION = "0.1.0"

app = FastAPI(
    title="FIFA 14 Studio API",
    version=APP_VERSION,
    description="API local em pt-BR para gerenciamento seguro de projetos FIFA 14.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError):
    """Padroniza erros 422 do Pydantic no formato `{detail: [{campo, mensagem}]}` em pt-BR."""
    detalhes = []
    for err in exc.errors():
        loc = err.get("loc", [])
        campo = str(loc[-1]) if loc else "body"
        detalhes.append({"campo": campo, "mensagem": err.get("msg", "Valor inválido.")})
    return JSONResponse(status_code=422, content={"detail": detalhes})


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception):
    """Registra o erro completo em log local e devolve mensagem legível em pt-BR."""
    import traceback

    try:
        log_base = Path(os.environ.get("FIFA14_STUDIO_DATA_DIR") or (Path.home() / "Documents" / "FIFA 14 Studio"))
        log_base.mkdir(parents=True, exist_ok=True)
        with (log_base / "studio_errors.log").open("a", encoding="utf-8") as fh:
            fh.write(f"\n--- {type(exc).__name__}: {exc} ---\n")
            fh.write(traceback.format_exc())
    except OSError:
        pass
    return JSONResponse(
        status_code=500,
        content={
            "detail": [
                {
                    "campo": "servidor",
                    "mensagem": f"{type(exc).__name__}: {exc}",
                }
            ]
        },
    )


@app.get("/api/health")
def health() -> dict[str, str]:
    """Health check básico da API."""
    return {"status": "ok", "versao": APP_VERSION}


app.include_router(players_router)
app.include_router(imports_router)
app.include_router(clubs_router)
app.include_router(patcher_router)
app.include_router(transfers_router)
app.include_router(lang_router)
app.include_router(world_router)
app.include_router(compdata_router)
app.include_router(modpack_router)
app.include_router(history_router)
app.include_router(system_router)

# No modo empacotado (.exe), o próprio FastAPI serve o build estático do React em /
_dist_env = os.environ.get("FIFA14_DIST_DIR")
if _dist_env:
    _dist_path = Path(_dist_env)
    _assets_path = _dist_path / "assets"
    if _assets_path.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_path)), name="assets")
    _index_html = _dist_path / "index.html"
    if _index_html.is_file():
        _dist_resolved = _dist_path.resolve()

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str):
            if full_path:
                target = (_dist_resolved / full_path).resolve()
                if target.is_relative_to(_dist_resolved) and target.is_file():
                    return FileResponse(str(target))
            return FileResponse(str(_index_html))
