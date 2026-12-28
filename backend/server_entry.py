"""Ponto de entrada do backend empacotado com PyInstaller para o executável Windows."""

from __future__ import annotations

import os
import uvicorn

from backend.app.main import app


if __name__ == "__main__":
    host = os.environ.get("FIFA14_HOST", "127.0.0.1")
    port = int(os.environ.get("FIFA14_PORT", "8000"))
    uvicorn.run(app, host=host, port=port, log_level="info")
