"""Teste de fumaça executável para validar leitura e escrita via `t3db_bridge`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Permite executar diretamente com `python backend/app/services/t3db_bridge_test.py`
ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.services.t3db_bridge import T3DBError, apply_batch, read_table


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Teste de fumaça da ponte Python <-> fifa-t3db."
    )
    parser.add_argument("--db", required=True, help="Caminho para fifa_ng_db.db")
    parser.add_argument("--meta", required=True, help="Caminho para fifa_ng_db-meta.xml")
    parser.add_argument("--table", default="players", help="Nome da tabela (padrão: players)")
    parser.add_argument("--sample", type=int, default=5, help="Quantidade de linhas para exibir")

    parser.add_argument(
        "--update",
        action="store_true",
        help="Executa um update_row + serialize em uma cópia (--out)",
    )
    parser.add_argument("--player-id", type=int, help="ID do jogador para testar atualização")
    parser.add_argument("--overall", type=int, default=99, help="Novo overallrating (padrão: 99)")
    parser.add_argument("--out", default="/tmp/fifa_test.db", help="Arquivo de saída da cópia")
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    try:
        result = read_table(args.db, args.meta, args.table)
    except T3DBError as exc:
        print(f"ERRO na leitura: {exc}")
        return 1

    rows = result.get("rows", [])
    total = len(rows)
    print(f"Tabela '{args.table}' lida com sucesso ({total} linha(s)).")
    print(f"Amostra dos primeiros {min(args.sample, total)} registro(s):")
    for idx, row in enumerate(rows[: args.sample], start=1):
        print(f"  [{idx}] {row}")

    out_summary = "nenhuma (somente leitura)"
    if args.update:
        if args.player_id is None:
            print("ERRO: informe --player-id ao usar --update.")
            return 1

        edits = [
            {
                "op": "update_row",
                "table": args.table,
                "key": {"playerid": args.player_id},
                "values": {"overallrating": args.overall},
            }
        ]
        try:
            written = apply_batch(args.db, args.meta, edits, args.out)
        except T3DBError as exc:
            print(f"ERRO na escrita: {exc}")
            return 1

        out_summary = f"{args.out} ({written} bytes)"
        print(f"Cópia atualizada com sucesso em: {out_summary}")

    print(f"OK: leitura de {total} linhas; escrita em {out_summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
