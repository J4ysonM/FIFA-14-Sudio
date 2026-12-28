"""Ponte segura entre Python e o formato binário t3db via worker Node.js (`fifa-t3db`).

IMPORTANTE: o código Python NUNCA escreve diretamente no arquivo `fifa_ng_db.db`.
Toda leitura e serialização binária (incluindo Huffman e cálculo de CRC) é delegada
ao worker em `scripts/t3db_worker`, garantindo uso da biblioteca `fifa-t3db`.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

# Raiz do repositório: backend/app/services/t3db_bridge.py -> parents[3]
PROJECT_ROOT = Path(__file__).resolve().parents[3]
_WORKER_ENV = os.environ.get("FIFA14_WORKER_DIR")
WORKER_DIR = Path(_WORKER_ENV) if _WORKER_ENV else (PROJECT_ROOT / "scripts" / "t3db_worker")


class T3DBError(RuntimeError):
    """Erro retornado pelo worker t3db ou falha ao executar o processo Node.js."""


def _run_worker(payload: dict[str, Any]) -> dict[str, Any]:
    """Serializa `payload` em JSON temporário e executa o worker Node.js.

    Lê o resultado exclusivamente do stdout como JSON e lança `T3DBError` caso o
    processo falhe ou retorne `ok: false`.
    """
    if not WORKER_DIR.exists():
        raise T3DBError(f"Diretório do worker não encontrado: {WORKER_DIR}")

    compiled_entry = WORKER_DIR / "index.js"
    worker_cmd = (
        ["node", "index.js"]
        if compiled_entry.exists()
        else ["node", "--loader", "ts-node/esm", "index.ts"]
    )

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".json",
            encoding="utf-8",
            delete=False,
        ) as tmp:
            json.dump(payload, tmp, ensure_ascii=False)
            tmp_path = Path(tmp.name)

        proc = subprocess.run(
            [*worker_cmd, str(tmp_path)],
            cwd=str(WORKER_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except FileNotFoundError as exc:
        raise T3DBError(
            "Node.js não encontrado no PATH. Instale o Node.js 20+ e rode 'npm install' em scripts/t3db_worker."
        ) from exc
    finally:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    stdout = proc.stdout.strip()
    if not stdout:
        stderr = proc.stderr.strip() or "sem detalhes no stderr"
        raise T3DBError(f"Worker t3db não retornou JSON (exit={proc.returncode}): {stderr}")

    # Pega a última linha não vazia caso alguma biblioteca imprima aviso antes do JSON
    last_line = stdout.splitlines()[-1]
    try:
        response = json.loads(last_line)
    except json.JSONDecodeError as exc:
        raise T3DBError(f"Resposta inválida do worker t3db: {stdout[:400]}") from exc

    if proc.returncode != 0 or not response.get("ok"):
        error_msg = response.get("error") or proc.stderr.strip() or "Erro desconhecido no worker t3db"
        raise T3DBError(f"Falha no worker t3db: {error_msg}")

    return response


def read_table(db_path: str | Path, meta_path: str | Path, table: str) -> dict[str, Any]:
    """Lê uma tabela do `fifa_ng_db.db` em modo somente leitura.

    Retorna dicionário no formato `{"info": ..., "rows": [...]}`.
    """
    resp = _run_worker(
        {
            "command": "read_table",
            "dbPath": str(Path(db_path).resolve()),
            "metaPath": str(Path(meta_path).resolve()),
            "table": table,
        }
    )
    return resp["data"]


def apply_batch(
    db_path: str | Path,
    meta_path: str | Path,
    edits: list[dict[str, Any]],
    out_path: str | Path,
) -> int:
    """Aplica um lote de edições em memória e grava UMA única cópia serializada.

    Cada item em `edits` deve seguir:
      - `{"op": "update_row", "table": "...", "key": {...}, "values": {...}}`
      - `{"op": "insert_row", "table": "...", "values": {...}}`
      - `{"op": "delete_row", "table": "...", "key": {...}}`

    Retorna a quantidade de bytes escritos em `out_path`.
    """
    if not edits:
        raise T3DBError("Nenhuma edição fornecida para apply_batch.")

    resp = _run_worker(
        {
            "command": "apply_batch",
            "dbPath": str(Path(db_path).resolve()),
            "metaPath": str(Path(meta_path).resolve()),
            "edits": edits,
            "outPath": str(Path(out_path).resolve()),
        }
    )
    return int(resp["data"]["bytesWritten"])


def get_key_definition(db_path: str | Path, meta_path: str | Path, table: str) -> dict[str, Any]:
    """Consulta a definição de chave primária da tabela, se suportado pelo `fifa-t3db`."""
    resp = _run_worker(
        {
            "command": "get_key_definition",
            "dbPath": str(Path(db_path).resolve()),
            "metaPath": str(Path(meta_path).resolve()),
            "table": table,
        }
    )
    return resp["data"]
