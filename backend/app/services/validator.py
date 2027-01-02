"""Validador de integridade para jogadores e projetos SQLite do FIFA 14 Studio."""

from __future__ import annotations

import sqlite3
from typing import Any

# Limites de validação exigidos pela API (compatíveis com schema.sql e motor FIFA 14)
RANGE_RULES: dict[str, tuple[int, int, str]] = {
    "overallrating": (1, 99, "Overall deve estar entre 1 e 99."),
    "potential": (1, 99, "Potencial deve estar entre 1 e 99."),
    "preferredposition1": (0, 27, "Posição principal deve estar entre 0 e 27."),
    "preferredposition2": (-1, 27, "Posição secundária deve estar entre -1 e 27."),
    "preferredposition3": (-1, 27, "Posição 3 deve estar entre -1 e 27."),
    "preferredposition4": (-1, 27, "Posição 4 deve estar entre -1 e 27."),
    "height": (150, 210, "Altura deve estar entre 150 e 210 cm."),
    "weight": (50, 120, "Peso deve estar entre 50 e 120 kg."),
    "weakfootabilitytypecode": (1, 5, "Perna ruim deve estar entre 1 e 5."),
    "skillmoves": (0, 4, "Fintas devem estar entre 0 e 4 (1 a 5 estrelas)."),
    "internationalrep": (1, 5, "Reputação internacional deve estar entre 1 e 5."),
}

ATTRIBUTE_COLUMNS: tuple[str, ...] = (
    "acceleration",
    "sprintspeed",
    "agility",
    "balance",
    "jumping",
    "stamina",
    "strength",
    "reactions",
    "ballcontrol",
    "dribbling",
    "finishing",
    "shotpower",
    "longshots",
    "shortpassing",
    "longpassing",
    "vision",
    "crossing",
    "curve",
    "freekickaccuracy",
    "headingaccuracy",
    "interceptions",
    "marking",
    "standingtackle",
    "slidingtackle",
    "gkdiving",
    "gkhandling",
    "gkkicking",
    "gkpositioning",
    "gkreflexes",
)

for _attr in ATTRIBUTE_COLUMNS:
    RANGE_RULES[_attr] = (1, 99, f"Atributo '{_attr}' deve estar entre 1 e 99.")

# Colunas editáveis aceitas no endpoint PATCH (alinhadas ao schema.sql)
EDITABLE_PLAYER_COLUMNS: frozenset[str] = frozenset(
    {
        "firstnameid",
        "lastnameid",
        "commonnameid",
        "playerjerseynameid",
        "nationality",
        "birthdate",
        "height",
        "weight",
        "preferredfoot",
        "weakfootabilitytypecode",
        "skillmoves",
        "preferredposition1",
        "preferredposition2",
        "preferredposition3",
        "preferredposition4",
        "overallrating",
        "potential",
        "internationalrep",
        "headassetid",
        "headclasscode",
        "hairtypecode",
        "contractvaliduntil",
        *ATTRIBUTE_COLUMNS,
    }
)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_player_patch(payload: dict[str, Any]) -> list[dict[str, str]]:
    """Valida campos parciais enviados em um PATCH de jogador.

    Retorna lista de erros no formato `[{"campo": ..., "mensagem": ...}]`.
    """
    errors: list[dict[str, str]] = []

    if not payload:
        return [{"campo": "body", "mensagem": "Nenhum campo informado para atualização."}]

    for campo, valor in payload.items():
        if campo not in EDITABLE_PLAYER_COLUMNS:
            errors.append(
                {
                    "campo": campo,
                    "mensagem": f"A coluna '{campo}' não é editável ou não existe no schema.",
                }
            )
            continue

        if valor is None:
            errors.append({"campo": campo, "mensagem": f"O campo '{campo}' não pode ser nulo."})
            continue

        if not _is_int(valor):
            errors.append({"campo": campo, "mensagem": f"O campo '{campo}' deve ser um número inteiro."})
            continue

        if campo == "preferredfoot" and valor not in (1, 2):
            errors.append(
                {
                    "campo": campo,
                    "mensagem": "Pé preferido deve ser 1 (direito) ou 2 (esquerdo).",
                }
            )
            continue

        if campo in RANGE_RULES:
            low, high, msg = RANGE_RULES[campo]
            if not (low <= valor <= high):
                errors.append({"campo": campo, "mensagem": msg})

    return errors


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def validate_project(conn: sqlite3.Connection) -> dict[str, Any]:
    """Executa todas as verificações de integridade sobre o projeto SQLite atual."""
    erros: list[dict[str, Any]] = []
    avisos: list[dict[str, Any]] = []

    # 1. playerid vazio ou duplicado
    null_ids = conn.execute("SELECT COUNT(*) AS total FROM players WHERE playerid IS NULL").fetchone()["total"]
    if null_ids > 0:
        erros.append(
            {
                "codigo": "PLAYER_ID_NULO",
                "campo": "playerid",
                "mensagem": f"Existem {null_ids} jogador(es) com playerid vazio/nulo.",
            }
        )

    dup_ids = conn.execute(
        """
        SELECT playerid, COUNT(*) AS total
        FROM players
        GROUP BY playerid
        HAVING COUNT(*) > 1
        """
    ).fetchall()
    for row in dup_ids:
        erros.append(
            {
                "codigo": "PLAYER_ID_DUPLICADO",
                "campo": "playerid",
                "playerid": row["playerid"],
                "mensagem": f"ID de jogador duplicado: {row['playerid']} ({row['total']} ocorrências).",
            }
        )

    # 2. Limites de atributos e biografia
    checks = [
        ("overallrating", "overallrating < 1 OR overallrating > 99", "Overall fora de 1..99"),
        ("potential", "potential < 1 OR potential > 99", "Potencial fora de 1..99"),
        ("preferredposition1", "preferredposition1 < 0 OR preferredposition1 > 27", "Posição fora de 0..27"),
        ("height", "height < 150 OR height > 210", "Altura fora de 150..210 cm"),
        ("weight", "weight < 50 OR weight > 120", "Peso fora de 50..120 kg"),
        ("preferredfoot", "preferredfoot NOT IN (1, 2)", "Pé preferido inválido (esperado 1 ou 2)"),
    ]
    for campo, condicao, descricao in checks:
        bad_rows = conn.execute(
            f"SELECT playerid, {campo} AS val FROM players WHERE {condicao} LIMIT 50"
        ).fetchall()
        for row in bad_rows:
            erros.append(
                {
                    "codigo": "LIMITE_INVALIDO",
                    "campo": campo,
                    "playerid": row["playerid"],
                    "mensagem": f"Jogador {row['playerid']}: {descricao} (valor={row['val']}).",
                }
            )

    # 3. Referências em teamplayerlinks -> teams
    if not _table_exists(conn, "teams"):
        avisos.append(
            {
                "codigo": "TABELA_TEAMS_AUSENTE",
                "mensagem": "A tabela 'teams' ainda não existe neste projeto; referências de time não foram validadas.",
            }
        )
    else:
        orphan_teams = conn.execute(
            """
            SELECT tpl.teamid, tpl.playerid
            FROM teamplayerlinks tpl
            LEFT JOIN teams t ON t.teamid = tpl.teamid
            WHERE t.teamid IS NULL
            LIMIT 50
            """
        ).fetchall()
        for row in orphan_teams:
            erros.append(
                {
                    "codigo": "TEAM_REFERENCIA_QUEBRADA",
                    "campo": "teamid",
                    "playerid": row["playerid"],
                    "mensagem": f"Vínculo quebrado: jogador {row['playerid']} aponta para teamid inexistente ({row['teamid']}).",
                }
            )

    # 3b. Integridade de ligas e vínculos teams -> leagues
    if _table_exists(conn, "leagues"):
        bad_leagues = conn.execute(
            """
            SELECT leagueid, leaguename, level
            FROM leagues
            WHERE TRIM(COALESCE(leaguename, '')) = '' OR level < 1 OR level > 10
            LIMIT 50
            """
        ).fetchall()
        for row in bad_leagues:
            erros.append(
                {
                    "codigo": "LIGA_INVALIDA",
                    "campo": "leagues",
                    "mensagem": (
                        f"Liga {row['leagueid']}: nome vazio ou nível ({row['level']}) fora de 1..10."
                    ),
                }
            )

        if _table_exists(conn, "teams"):
            orphan_leagues = conn.execute(
                """
                SELECT t.teamid, t.teamname, t.leagueid
                FROM teams t
                LEFT JOIN leagues l ON l.leagueid = t.leagueid
                WHERE typeof(t.leagueid) = 'integer' AND t.leagueid > 0 AND l.leagueid IS NULL
                LIMIT 50
                """
            ).fetchall()
            for row in orphan_leagues:
                erros.append(
                    {
                        "codigo": "LEAGUE_REFERENCIA_QUEBRADA",
                        "campo": "leagueid",
                        "mensagem": (
                            f"Clube {row['teamname']} ({row['teamid']}) aponta para leagueid inexistente ({row['leagueid']})."
                        ),
                    }
                )

    # 4. Avisos úteis: conflitos de headassetid > 0
    dup_faces = conn.execute(
        """
        SELECT headassetid, COUNT(*) AS total
        FROM players
        WHERE headassetid > 0
        GROUP BY headassetid
        HAVING COUNT(*) > 1
        LIMIT 20
        """
    ).fetchall()
    for row in dup_faces:
        avisos.append(
            {
                "codigo": "HEADASSET_CONFLITO",
                "campo": "headassetid",
                "mensagem": f"headassetid {row['headassetid']} compartilhado por {row['total']} jogadores.",
            }
        )

    # 5. Avisos úteis: playernames órfãos (exceto ID 0 reservado)
    orphan_names = conn.execute(
        """
        SELECT COUNT(*) AS total
        FROM playernames pn
        WHERE pn.nameid > 0
          AND NOT EXISTS (
              SELECT 1 FROM players p
              WHERE p.firstnameid = pn.nameid
                 OR p.lastnameid = pn.nameid
                 OR p.commonnameid = pn.nameid
                 OR p.playerjerseynameid = pn.nameid
          )
        """
    ).fetchone()["total"]
    if orphan_names > 0:
        avisos.append(
            {
                "codigo": "PLAYERNAMES_ORFAOS",
                "mensagem": f"Há {orphan_names} registro(s) órfão(s) em 'playernames' sem uso por jogadores.",
            }
        )

    return {
        "ok": len(erros) == 0,
        "erros": erros,
        "avisos": avisos,
    }
