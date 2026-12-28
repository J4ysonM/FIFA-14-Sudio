"""Ponto de entrada da API FastAPI do FIFA 14 Studio."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.api.imports import router as imports_router
from backend.app.api.players import router as players_router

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


@app.get("/api/health")
def health() -> dict[str, str]:
    """Health check básico da API."""
    return {"status": "ok", "versao": APP_VERSION}


app.include_router(players_router)
app.include_router(imports_router)
