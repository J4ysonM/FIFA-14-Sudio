"""Analisador de logs de crash e diagnóstico preventivo do Modo Carreira (FIFA 14).

Combina:
  1. Varredura automática de dumps/logs em `Documentos/FIFA 14`, pasta do jogo e pasta do Studio.
  2. Leitura segura de arquivos `.txt`, `.log` e minidumps `.dmp` (extração de strings ASCII/UTF-16LE).
  3. Detecção de assinaturas clássicas de crash do FIFA 14 (1 de julho, Access Violation,
     Stack Overflow, erros de IDs, ligas/compdata, elencos e assets `.rx3`/`.dds`/`.bh`).
  4. Cruzamento de IDs encontrados no log com o projeto SQLite atual e checagem preventiva
     de integridade do Modo Carreira (contratos, idades, elencos curtos, goleiros, duplicatas).
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any

from backend.app.core.safety import detect_documents_fifa_dir, list_squad_files
from backend.app.services.history_service import record_undo

MAX_LOG_READ_BYTES = 8 * 1024 * 1024  # 8 MB para leitura rápida e segura de .dmp/.log
FIFA14_REF_DATE = date(2013, 9, 1)
EA_EPOCH_DATE = date(1582, 10, 14)

SEVERITY_ORDER = {"critico": 0, "alto": 1, "aviso": 2, "info": 3}

# Limites seguros no motor do FIFA 14 (Modo Carreira)
MAX_SAFE_PLAYER_ID = 399999
MAX_SAFE_TEAM_ID = 199999
MAX_SAFE_LEAGUE_ID = 99999

_HEX_CODE_RE = re.compile(r"\b0x[0-9a-fA-F]{8}\b")
_MODULE_RE = re.compile(
    r"\b([a-zA-Z0-9_.-]+\.(?:exe|dll|sys|rx3|dds|big|bh|db))\b",
    re.IGNORECASE,
)
_PLAYER_ID_RE = re.compile(r"\b(?:player\s*_?id|playerid|jogador(?:\s+id)?)\s*[:=#]?\s*(\d{1,7})\b", re.IGNORECASE)
_TEAM_ID_RE = re.compile(r"\b(?:team\s*_?id|teamid|clube(?:\s+id)?|time(?:\s+id)?)\s*[:=#]?\s*(\d{1,7})\b", re.IGNORECASE)
_LEAGUE_ID_RE = re.compile(r"\b(?:league\s*_?id|leagueid|liga(?:\s+id)?)\s*[:=#]?\s*(\d{1,6})\b", re.IGNORECASE)
_ASCII_STR_RE = re.compile(rb"[\x20-\x7e]{5,180}")
_UTF16_STR_RE = re.compile(rb"(?:[\x20-\x7e]\x00){5,180}")


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _ea_days_to_date(ea_days: int) -> date | None:
    try:
        from datetime import timedelta

        if ea_days <= 0 or ea_days > 300000:
            return None
        return EA_EPOCH_DATE + timedelta(days=int(ea_days))
    except (OverflowError, ValueError, TypeError):
        return None


def _age_in_fifa14(ea_days: int) -> int | None:
    bdate = _ea_days_to_date(ea_days)
    if bdate is None:
        return None
    years = FIFA14_REF_DATE.year - bdate.year
    if (FIFA14_REF_DATE.month, FIFA14_REF_DATE.day) < (bdate.month, bdate.day):
        years -= 1
    return years


def extract_text_from_log_bytes(data: bytes) -> str:
    """Extrai texto legível de logs `.txt`/`.log` ou strings relevantes de minidumps `.dmp`."""
    if not data:
        return ""
    sample = data[:MAX_LOG_READ_BYTES]

    # Detecta Windows Minidump ('MDMP') ou conteúdo majoritariamente binário
    is_binary = sample.startswith(b"MDMP") or (b"\x00" in sample[:1024])
    if is_binary:
        found: list[str] = []
        seen: set[str] = set()
        for m in _UTF16_STR_RE.findall(sample):
            try:
                s = m.decode("utf-16le", errors="ignore").strip()
            except Exception:
                continue
            if len(s) >= 5 and s not in seen:
                seen.add(s)
                found.append(s)
        for m in _ASCII_STR_RE.findall(sample):
            s = m.decode("latin1", errors="ignore").strip()
            if len(s) >= 5 and s not in seen:
                seen.add(s)
                found.append(s)
        # Mantém apenas linhas mais informativas se o dump for gigante
        priority_kw = (
            "fifa", "crash", "error", "exception", "0xc000", "0x8000", "0xe06d",
            "dll", "exe", "rx3", "dds", "big", "bh", "db", "compdata", "career",
            "squad", "player", "team", "league", "july", "julho", "d3d", "dxgi",
            "msvcr", "ntdll", "kernel", "contract", "transfer", "t3db", "sqlite",
        )
        prioritized = [s for s in found if any(k in s.lower() for k in priority_kw)]
        combined = prioritized[:350] if prioritized else found[:250]
        return "\n".join(combined)

    for enc in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            return sample.decode(enc)
        except UnicodeDecodeError:
            continue
    return sample.decode("latin-1", errors="ignore")


def _is_candidate_log_file(path: Path) -> bool:
    name = path.name.lower()
    if name.startswith("fifacrashdump") or name == "studio_errors.log":
        return True
    if path.suffix.lower() in (".dmp", ".log"):
        return True
    if path.suffix.lower() == ".txt" and any(
        kw in name for kw in ("crash", "dump", "error", "erro", "fifa", "log", "report", "event")
    ):
        return True
    return False


def discover_crash_logs(
    conn: sqlite3.Connection,
    studio_data_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Lista arquivos de crash/log encontrados em Documentos/FIFA 14, pasta do jogo e pasta do Studio."""
    roots: list[tuple[Path, str]] = []
    docs_dir = detect_documents_fifa_dir()
    if docs_dir is not None and docs_dir.is_dir():
        roots.append((docs_dir, "documents"))

    try:
        meta = conn.execute("SELECT fifa_install_path FROM project_meta WHERE id = 1").fetchone()
        if meta and meta["fifa_install_path"]:
            install = Path(str(meta["fifa_install_path"]))
            if install.is_dir():
                roots.append((install, "game"))
                if (install / "Game").is_dir():
                    roots.append((install / "Game", "game"))
    except sqlite3.Error:
        pass

    base_data = studio_data_dir
    if base_data is None:
        env_dir = os.environ.get("FIFA14_STUDIO_DATA_DIR")
        base_data = Path(env_dir) if env_dir else (Path.home() / "Documents" / "FIFA 14 Studio")
    if base_data.is_dir():
        roots.append((base_data, "studio"))

    found: list[dict[str, Any]] = []
    seen: set[Path] = set()
    for root, origin in roots:
        try:
            entries = list(root.iterdir())
        except OSError:
            continue
        for entry in entries:
            if not entry.is_file() or not _is_candidate_log_file(entry):
                continue
            try:
                resolved = entry.resolve()
                if resolved in seen:
                    continue
                st = resolved.stat()
            except OSError:
                continue
            seen.add(resolved)
            found.append(
                {
                    "nome": resolved.name,
                    "caminho": str(resolved),
                    "tamanho_bytes": int(st.st_size),
                    "modificado_em": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
                    "origem": origin,
                }
            )

    found.sort(key=lambda item: item["modificado_em"], reverse=True)
    return found[:25]


AUTO_FIX_SPECS: dict[str, str] = {
    "TPL_PLAYER_ORFAO": "Remover vínculos de elenco órfãos",
    "JOGADOR_MULTIPLOS_CLUBES": "Manter apenas o clube principal de cada jogador",
    "CONTRATO_INVALIDO_JULHO": "Ajustar contratos inválidos para 2016",
    "IDADE_EXTREMA_CARREIRA": "Ajustar datas de nascimento extremas para faixa segura",
    "PLAYERNAME_REFERENCIA_QUEBRADA": "Redefinir referências quebradas de nome para padrão (0)",
    "LIGA_ID_OU_NIVEL_INVALIDO": "Corrigir nível (1–10) e nomes em branco de ligas",
    "CLUBE_LIGA_INEXISTENTE": "Limpar liga inexistente em clubes órfãos",
    "CLUBE_SEM_GOLEIRO": "Definir um goleiro (GOL) nos clubes sem goleiro",
    "CAMISA_DUPLICADA_CLUBE": "Renumerar camisas duplicadas no mesmo clube",
}


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    return {str(r["name"]) for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}


def _update_raw_json(raw_str: str | None, updates: dict[str, Any]) -> str:
    try:
        data = json.loads(raw_str or "{}")
        if not isinstance(data, dict):
            data = {}
    except Exception:
        data = {}
    for k, v in updates.items():
        if v is None:
            data.pop(k, None)
        else:
            data[k] = v
    return json.dumps(data, ensure_ascii=False)


def _date_to_ea_days(d: date) -> int:
    return (d - EA_EPOCH_DATE).days


def _make_diag(
    codigo: str,
    severidade: str,
    categoria: str,
    titulo: str,
    detalhe: str,
    solucao: str,
    evidencias: list[str] | None = None,
) -> dict[str, Any]:
    action_label = AUTO_FIX_SPECS.get(codigo)
    return {
        "codigo": codigo,
        "severidade": severidade,
        "categoria": categoria,
        "titulo": titulo,
        "detalhe": detalhe,
        "solucao": solucao,
        "evidencias": (evidencias or [])[:8],
        "corrigivel": action_label is not None,
        "acao_correcao": action_label,
    }


def _risk_level(diags: list[dict[str, Any]]) -> str:
    if any(d["severidade"] == "critico" for d in diags):
        return "critico"
    if any(d["severidade"] == "alto" for d in diags):
        return "alto"
    if any(d["severidade"] == "aviso" for d in diags):
        return "medio"
    return "baixo"


def _compute_career_health(conn: sqlite3.Connection) -> tuple[list[dict[str, Any]], int]:
    """Executa verificações preventivas específicas do Modo Carreira no SQLite do projeto."""
    diags: list[dict[str, Any]] = []
    checks_ok = 0

    # 1. IDs de jogadores inválidos / fora de faixa segura / duplicados
    bad_pids = conn.execute(
        """
        SELECT playerid FROM players
        WHERE playerid IS NULL OR playerid <= 0 OR playerid > ?
        LIMIT 30
        """,
        (MAX_SAFE_PLAYER_ID,),
    ).fetchall()
    if bad_pids:
        ev = [f"playerid={r['playerid']}" for r in bad_pids[:6]]
        diags.append(
            _make_diag(
                "PLAYER_ID_FAIXA_INVALIDA",
                "critico",
                "ids",
                f"{len(bad_pids)} jogador(es) com ID fora da faixa segura do FIFA 14",
                (
                    f"Foram encontrados playerids nulos, negativos ou acima de {MAX_SAFE_PLAYER_ID}. "
                    "O motor do Modo Carreira usa vetores internos limitados e costuma travar ao "
                    "processar transferências, olheiros ou virada de temporada com IDs inválidos."
                ),
                "Exclua ou recrie os jogadores listados usando a geração automática de IDs (a partir de 250000).",
                ev,
            )
        )
    else:
        checks_ok += 1

    # 2. Jogadores vinculados a múltiplos clubes (bug clássico de 1 de julho)
    if _table_exists(conn, "teamplayerlinks"):
        multi_club = conn.execute(
            """
            SELECT playerid, COUNT(DISTINCT teamid) AS total_clubes
            FROM teamplayerlinks
            GROUP BY playerid
            HAVING COUNT(DISTINCT teamid) > 1
            LIMIT 25
            """
        ).fetchall()
        if multi_club:
            ev = [f"Jogador {r['playerid']} em {r['total_clubes']} clubes" for r in multi_club[:6]]
            diags.append(
                _make_diag(
                    "JOGADOR_MULTIPLOS_CLUBES",
                    "alto",
                    "1_julho",
                    f"{len(multi_club)} jogador(es) vinculado(s) a mais de um clube",
                    (
                        "Um atleta presente em dois ou mais clubes simultaneamente em `teamplayerlinks` "
                        "gera conflito de contrato e encerramento de empréstimo no dia 1 de julho."
                    ),
                    "Abra cada jogador listado e transfira ou libere os vínculos duplicados deixando apenas um clube principal.",
                    ev,
                )
            )
        else:
            checks_ok += 1

        # 3. Referências quebradas de jogadores ou clubes em teamplayerlinks
        orphan_tpl_players = conn.execute(
            """
            SELECT tpl.playerid, tpl.teamid
            FROM teamplayerlinks tpl
            LEFT JOIN players p ON p.playerid = tpl.playerid
            WHERE p.playerid IS NULL
            LIMIT 20
            """
        ).fetchall()
        if orphan_tpl_players:
            ev = [f"teamid={r['teamid']} → playerid={r['playerid']}" for r in orphan_tpl_players[:6]]
            diags.append(
                _make_diag(
                    "TPL_PLAYER_ORFAO",
                    "critico",
                    "ids",
                    f"{len(orphan_tpl_players)} vínculo(s) apontando para jogador inexistente",
                    "A tabela de elencos referencia IDs de jogadores que foram removidos ou não existem.",
                    "Remova os vínculos órfãos ou restaure o jogador antes de aplicar o patch no jogo.",
                    ev,
                )
            )
        else:
            checks_ok += 1

    # 4. Contratos inválidos (trigger clássico de crash em 1 de julho)
    bad_contracts = conn.execute(
        """
        SELECT playerid, contractvaliduntil
        FROM players
        WHERE contractvaliduntil IS NULL OR contractvaliduntil < 2013 OR contractvaliduntil > 2026
        LIMIT 30
        """
    ).fetchall()
    if bad_contracts:
        ev = [
            f"ID {r['playerid']}: contrato={r['contractvaliduntil']}"
            for r in bad_contracts[:6]
        ]
        diags.append(
            _make_diag(
                "CONTRATO_INVALIDO_JULHO",
                "alto",
                "1_julho",
                f"{len(bad_contracts)} jogador(es) com ano de contrato inválido",
                (
                    "Datas de término de contrato menores que 2013 ou muito altas (> 2026) "
                    "causam travamentos na renovação automática de elencos em 1 de julho."
                ),
                "Ajuste `contractvaliduntil` dos jogadores afetados para um ano válido (ex.: 2014 a 2020).",
                ev,
            )
        )
    else:
        checks_ok += 1

    # 5. Datas de nascimento extremas (jogadores < 15 anos ou > 50 anos em 2013)
    age_issues: list[str] = []
    bdate_rows = conn.execute("SELECT playerid, birthdate FROM players LIMIT 25000").fetchall()
    for br in bdate_rows:
        age = _age_in_fifa14(int(br["birthdate"] or 0))
        if age is None or age < 15 or age > 50:
            age_issues.append(f"ID {br['playerid']} (idade≈{age if age is not None else '?'})")
            if len(age_issues) >= 12:
                break
    if age_issues:
        diags.append(
            _make_diag(
                "IDADE_EXTREMA_CARREIRA",
                "aviso",
                "1_julho",
                "Jogadores com data de nascimento extrema detectados",
                (
                    "Atletas com menos de 15 anos ou mais de 50 anos na época 2013/14 podem disparar "
                    "erros de aposentadoria/base ou encerrar o Modo Carreira na transição de temporada."
                ),
                "Revise o nascimento dos jogadores listados para idades entre 16 e 45 anos.",
                age_issues[:6],
            )
        )
    else:
        checks_ok += 1

    # 6. Nacionalidades ou nomes inexistentes
    if _table_exists(conn, "nations"):
        bad_nat = conn.execute(
            """
            SELECT p.playerid, p.nationality
            FROM players p
            LEFT JOIN nations n ON n.nationid = p.nationality
            WHERE n.nationid IS NULL
            LIMIT 20
            """
        ).fetchall()
        if bad_nat:
            ev = [f"ID {r['playerid']} → nationality={r['nationality']}" for r in bad_nat[:6]]
            diags.append(
                _make_diag(
                    "NACIONALIDADE_INVALIDA",
                    "critico",
                    "ids",
                    f"{len(bad_nat)} jogador(es) com nacionalidade inexistente",
                    "IDs de país inválidos quebram convocações de seleções e telas de negociação.",
                    "Corrija o campo País/Nacionalidade dos atletas afetados para um país válido da lista.",
                    ev,
                )
            )
        else:
            checks_ok += 1

    if _table_exists(conn, "playernames"):
        bad_names = conn.execute(
            """
            SELECT p.playerid
            FROM players p
            WHERE NOT EXISTS (SELECT 1 FROM playernames fn WHERE fn.nameid = p.firstnameid)
               OR NOT EXISTS (SELECT 1 FROM playernames ln WHERE ln.nameid = p.lastnameid)
            LIMIT 20
            """
        ).fetchall()
        if bad_names:
            ev = [f"playerid={r['playerid']}" for r in bad_names[:6]]
            diags.append(
                _make_diag(
                    "PLAYERNAME_REFERENCIA_QUEBRADA",
                    "critico",
                    "ids",
                    f"{len(bad_names)} jogador(es) sem referência válida de nome",
                    "IDs de primeiro nome ou sobrenome ausentes em `playernames`/`editedplayernames` travam menus e narração.",
                    "Reabra e salve os jogadores listados para recriar as entradas de nome corretamente.",
                    ev,
                )
            )
        else:
            checks_ok += 1

    # 7. Ligas inválidas, órfãs ou com poucos clubes
    if _table_exists(conn, "leagues"):
        bad_lg_ids = conn.execute(
            """
            SELECT leagueid, leaguename, level
            FROM leagues
            WHERE leagueid <= 0 OR leagueid > ? OR TRIM(COALESCE(leaguename, '')) = '' OR level < 1 OR level > 10
            LIMIT 25
            """,
            (MAX_SAFE_LEAGUE_ID,),
        ).fetchall()
        if bad_lg_ids:
            ev = [
                f"Liga {r['leagueid']} ('{r['leaguename']}', nível={r['level']})"
                for r in bad_lg_ids[:6]
            ]
            diags.append(
                _make_diag(
                    "LIGA_ID_OU_NIVEL_INVALIDO",
                    "critico",
                    "ligas",
                    f"{len(bad_lg_ids)} liga(s) com ID, nome ou divisão inválidos",
                    "IDs de liga fora da faixa válida ou nível fora de 1..10 impedem a criação do calendário no Modo Carreira.",
                    "Corrija o nome e nível (1 a 10) da liga ou remova a liga customizada com ID inválido.",
                    ev,
                )
            )
        else:
            checks_ok += 1

        if _table_exists(conn, "teams"):
            orphan_lg = conn.execute(
                """
                SELECT t.teamid, t.teamname, t.leagueid
                FROM teams t
                LEFT JOIN leagues l ON l.leagueid = t.leagueid
                WHERE typeof(t.leagueid) = 'integer' AND t.leagueid > 0 AND l.leagueid IS NULL
                LIMIT 25
                """
            ).fetchall()
            if orphan_lg:
                ev = [
                    f"{r['teamname']} ({r['teamid']}) → leagueid={r['leagueid']}"
                    for r in orphan_lg[:6]
                ]
                diags.append(
                    _make_diag(
                        "CLUBE_LIGA_INEXISTENTE",
                        "critico",
                        "ligas",
                        f"{len(orphan_lg)} clube(s) apontando para liga inexistente",
                        "Clubes ligados a um `leagueid` ausente derrubam o carregamento da temporada e das tabelas.",
                        "Vincule esses clubes a uma liga válida na aba Clubes ou restaure a liga removida.",
                        ev,
                    )
                )
            else:
                checks_ok += 1

            small_leagues = conn.execute(
                """
                SELECT l.leagueid, l.leaguename, COUNT(t.teamid) AS total_clubes
                FROM leagues l
                LEFT JOIN teams t ON t.leagueid = l.leagueid
                GROUP BY l.leagueid
                HAVING total_clubes = 0 OR total_clubes = 1
                LIMIT 20
                """
            ).fetchall()
            if small_leagues:
                ev = [
                    f"{r['leaguename']} (ID {r['leagueid']}): {r['total_clubes']} clube(s)"
                    for r in small_leagues[:6]
                ]
                diags.append(
                    _make_diag(
                        "LIGA_VAZIA_OU_INCOMPLETA",
                        "aviso",
                        "ligas",
                        f"{len(small_leagues)} liga(s) com 0 ou 1 clube",
                        "Ligas vazias ou com apenas 1 time podem travar o sorteio de rodadas se forem referenciadas por `compdata`.",
                        "Evite deixar ligas ativas sem clubes ou mantenha ao menos os clubes originais da liga.",
                        ev,
                    )
                )

    # 8. Clubes com elenco curto (< 16 jogadores) ou sem goleiro
    if _table_exists(conn, "teams") and _table_exists(conn, "teamplayerlinks"):
        bad_team_ids = conn.execute(
            """
            SELECT teamid, teamname FROM teams
            WHERE teamid <= 0 OR teamid > ? OR TRIM(COALESCE(teamname, '')) = ''
            LIMIT 20
            """,
            (MAX_SAFE_TEAM_ID,),
        ).fetchall()
        if bad_team_ids:
            ev = [f"Clube {r['teamid']} ('{r['teamname']}')" for r in bad_team_ids[:6]]
            diags.append(
                _make_diag(
                    "CLUBE_ID_INVALIDO",
                    "critico",
                    "ids",
                    f"{len(bad_team_ids)} clube(s) com ID ou nome inválido",
                    "Clubes com ID nulo, negativo, muito alto ou sem nome causam falha ao carregar partidas e tabelas.",
                    "Corrija o nome ou exclua o clube inválido e recrie usando um ID válido.",
                    ev,
                )
            )
        else:
            checks_ok += 1

        short_squads = conn.execute(
            """
            SELECT t.teamid, t.teamname, COUNT(tpl.playerid) AS qtd
            FROM teams t
            LEFT JOIN teamplayerlinks tpl ON tpl.teamid = t.teamid
            GROUP BY t.teamid
            HAVING qtd > 0 AND qtd < 16
            ORDER BY qtd ASC
            LIMIT 20
            """
        ).fetchall()
        if short_squads:
            crit_short = [r for r in short_squads if int(r["qtd"]) < 11]
            ev = [f"{r['teamname']} (ID {r['teamid']}): {r['qtd']} jogador(es)" for r in short_squads[:6]]
            diags.append(
                _make_diag(
                    "ELENCO_MUITO_CURTO",
                    "alto" if crit_short else "aviso",
                    "elencos",
                    f"{len(short_squads)} clube(s) com menos de 16 jogadores no elenco",
                    (
                        "Clubes com menos de 11 jogadores (ou sem reservas após lesões/suspensões) "
                        "podem travar a simulação de partidas no Modo Carreira."
                    ),
                    "Adicione ou transfira jogadores para que cada clube tenha pelo menos 16 a 18 atletas.",
                    ev,
                )
            )
        else:
            checks_ok += 1

        no_gk = conn.execute(
            """
            SELECT t.teamid, t.teamname
            FROM teams t
            WHERE EXISTS (SELECT 1 FROM teamplayerlinks tpl WHERE tpl.teamid = t.teamid)
              AND NOT EXISTS (
                  SELECT 1 FROM teamplayerlinks tpl
                  JOIN players p ON p.playerid = tpl.playerid
                  WHERE tpl.teamid = t.teamid AND p.preferredposition1 = 0
              )
            LIMIT 20
            """
        ).fetchall()
        if no_gk:
            ev = [f"{r['teamname']} (ID {r['teamid']})" for r in no_gk[:6]]
            diags.append(
                _make_diag(
                    "CLUBE_SEM_GOLEIRO",
                    "aviso",
                    "elencos",
                    f"{len(no_gk)} clube(s) com elenco sem nenhum goleiro (GOL)",
                    "Equipes sem goleiro registrado geram substituições inválidas ou travam ao escalar o time titular.",
                    "Contrate ou ajuste a posição principal (0 = GOL) de pelo menos um atleta em cada clube listado.",
                    ev,
                )
            )
        else:
            checks_ok += 1

        dup_jerseys = conn.execute(
            """
            SELECT teamid, jerseynumber, COUNT(*) AS qtd
            FROM teamplayerlinks
            GROUP BY teamid, jerseynumber
            HAVING COUNT(*) > 1
            LIMIT 15
            """
        ).fetchall()
        if dup_jerseys:
            ev = [
                f"Clube {r['teamid']}: camisa #{r['jerseynumber']} ({r['qtd']} jogadores)"
                for r in dup_jerseys[:6]
            ]
            diags.append(
                _make_diag(
                    "CAMISA_DUPLICADA_CLUBE",
                    "info",
                    "elencos",
                    f"{len(dup_jerseys)} conflito(s) de número de camisa no mesmo clube",
                    "Dois jogadores com a mesma camisa não costumam travar o jogo, mas geram inconsistência visual nos menus e partidas.",
                    "Altere a numeração repetida na aba Elenco do clube.",
                    ev,
                )
            )

    # 9. Histórico de alterações arriscadas para `compdata` / 1 de julho
    if _table_exists(conn, "audit_log"):
        risky_logs = conn.execute(
            """
            SELECT action, COUNT(*) AS qtd
            FROM audit_log
            WHERE action IN ('exclusao_liga', 'exclusao_clube', 'troca_id_liga')
            GROUP BY action
            """
        ).fetchall()
        risk_map = {str(r["action"]): int(r["qtd"]) for r in risky_logs}
        if risk_map:
            parts: list[str] = []
            if risk_map.get("exclusao_liga"):
                parts.append(f"{risk_map['exclusao_liga']} exclusão(ões) de liga")
            if risk_map.get("exclusao_clube"):
                parts.append(f"{risk_map['exclusao_clube']} exclusão(ões) de clube")
            if risk_map.get("troca_id_liga"):
                parts.append(f"{risk_map['troca_id_liga']} troca(s) de ID de liga")
            diags.append(
                _make_diag(
                    "COMPDATA_DESALINHADO_HISTORICO",
                    "alto",
                    "1_julho",
                    "Alterações estruturais de alto risco detectadas no histórico",
                    (
                        "Os arquivos de torneio e calendário do jogo (`compdata`) não são reescritos "
                        "automaticamente. Exclusões de ligas/clubes ou troca de IDs são a principal "
                        "causa de crash ao iniciar o Modo Carreira ou avançar em 1 de julho."
                    ),
                    "Teste um novo Modo Carreira simulando até 1 de julho. Se fechar, restaure o último backup seguro na aba Patch.",
                    parts,
                )
            )
        else:
            checks_ok += 1

    # 10. Cache `Squads*` presente em Documentos/FIFA 14
    docs_dir = detect_documents_fifa_dir()
    squads = list_squad_files(docs_dir)
    if squads:
        diags.append(
            _make_diag(
                "SQUADS_CACHE_ATIVO",
                "aviso",
                "elencos",
                f"{len(squads)} arquivo(s) de elenco em cache encontrado(s) em Documentos/FIFA 14",
                (
                    "Arquivos `Squads*` antigos podem conflitar com o `fifa_ng_db.db` modificado "
                    "e provocar fechamento inesperado ao abrir o jogo ou carregar o Modo Carreira."
                ),
                "Mantenha marcada a opção 'Arquivar e limpar arquivos de elenco (Squads*)' ao aplicar o patch.",
                [s["nome"] for s in squads[:6]],
            )
        )
    else:
        checks_ok += 1

    return diags, checks_ok


def _cross_check_log_ids(
    conn: sqlite3.Connection,
    text: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extrai playerid/teamid/leagueid citados no log e cruza com o banco SQLite do projeto."""
    cited: list[dict[str, Any]] = []
    extra_diags: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()

    def _collect(pattern: re.Pattern[str], kind: str) -> list[int]:
        ids: list[int] = []
        for match in pattern.findall(text):
            try:
                val = int(match)
            except ValueError:
                continue
            key = (kind, val)
            if key not in seen:
                seen.add(key)
                ids.append(val)
        return ids[:20]

    player_ids = _collect(_PLAYER_ID_RE, "playerid")
    team_ids = _collect(_TEAM_ID_RE, "teamid")
    league_ids = _collect(_LEAGUE_ID_RE, "leagueid")

    missing_refs: list[str] = []
    for pid in player_ids:
        row = conn.execute(
            "SELECT playerid, is_custom, is_modified, overallrating FROM players WHERE playerid = ?",
            (pid,),
        ).fetchone()
        if row is None:
            cited.append(
                {
                    "tipo": "playerid",
                    "id": pid,
                    "encontrado_no_projeto": False,
                    "detalhe": "Não encontrado no projeto atual (pode ter sido excluído ou estar inválido).",
                }
            )
            missing_refs.append(f"playerid={pid}")
        else:
            flags = []
            if row["is_custom"]:
                flags.append("custom")
            if row["is_modified"]:
                flags.append("editado")
            tag = f" ({', '.join(flags)})" if flags else ""
            cited.append(
                {
                    "tipo": "playerid",
                    "id": pid,
                    "encontrado_no_projeto": True,
                    "detalhe": f"Presente no projeto · OVR {row['overallrating']}{tag}",
                }
            )

    if _table_exists(conn, "teams"):
        for tid in team_ids:
            row = conn.execute(
                "SELECT teamid, teamname, leagueid FROM teams WHERE teamid = ?",
                (tid,),
            ).fetchone()
            if row is None:
                cited.append(
                    {
                        "tipo": "teamid",
                        "id": tid,
                        "encontrado_no_projeto": False,
                        "detalhe": "Clube não existe no projeto atual (referência possivelmente órfã).",
                    }
                )
                missing_refs.append(f"teamid={tid}")
            else:
                cited.append(
                    {
                        "tipo": "teamid",
                        "id": tid,
                        "encontrado_no_projeto": True,
                        "detalhe": f"{row['teamname']} (Liga {row['leagueid'] or 'N/A'})",
                    }
                )

    if _table_exists(conn, "leagues"):
        for lid in league_ids:
            row = conn.execute(
                "SELECT leagueid, leaguename, level, is_custom FROM leagues WHERE leagueid = ?",
                (lid,),
            ).fetchone()
            if row is None:
                cited.append(
                    {
                        "tipo": "leagueid",
                        "id": lid,
                        "encontrado_no_projeto": False,
                        "detalhe": "Liga não encontrada no projeto atual (risco de conflito com compdata).",
                    }
                )
                missing_refs.append(f"leagueid={lid}")
            else:
                tag = " · custom" if row["is_custom"] else ""
                cited.append(
                    {
                        "tipo": "leagueid",
                        "id": lid,
                        "encontrado_no_projeto": True,
                        "detalhe": f"{row['leaguename']} (Div. {row['level']}{tag})",
                    }
                )

    if missing_refs:
        extra_diags.append(
            _make_diag(
                "LOG_IDS_AUSENTES_PROJETO",
                "critico",
                "ids",
                f"{len(missing_refs)} ID(s) citado(s) no log não existem no projeto",
                "O log referencia jogadores, clubes ou ligas ausentes no banco SQLite — forte indício de vínculo quebrado ou exclusão de registro usado pelo jogo.",
                "Restaure o backup anterior ou corrija as referências para os IDs exibidos abaixo.",
                missing_refs[:8],
            )
        )

    return cited, extra_diags


def _analyze_log_signatures(text: str) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Identifica assinaturas conhecidas de erro no texto extraído de logs/dumps."""
    low = text.lower()
    diags: list[dict[str, Any]] = []
    error_codes = sorted({c.lower() for c in _HEX_CODE_RE.findall(text)})[:12]
    modules = sorted({m.lower() for m in _MODULE_RE.findall(text)})[:16]

    def _hits(*terms: str) -> list[str]:
        return [t for t in terms if t in low]

    # 1. Travamento em 1 de julho / virada de temporada
    july_hits = _hits(
        "july 1", "1 july", "1 de julho", "01/07", "07/01", "julho",
        "season rollover", "end of season", "next season", "compdata",
        "tournament", "contract", "transfer", "retirement",
    )
    if july_hits:
        diags.append(
            _make_diag(
                "LOG_JULY_1_ROLLOVER",
                "critico",
                "1_julho",
                "Assinatura de travamento na virada de temporada (1 de julho)",
                (
                    "O log menciona eventos típicos da transição de temporada do Modo Carreira "
                    "(contratos, transferências, aposentadorias, tabelas de liga ou `compdata`)."
                ),
                (
                    "Verifique jogadores em múltiplos clubes, contratos inválidos (<2013 ou >2026), "
                    "idades extremas e qualquer exclusão/troca de ID de liga. Teste em um novo Carreira "
                    "ou restaure o backup pré-patch se o erro persistir."
                ),
                july_hits[:6],
            )
        )

    # 2. Access Violation (0xC0000005)
    av_hits = _hits("0xc0000005", "access violation", "access_violation", "segmentation fault")
    if av_hits:
        diags.append(
            _make_diag(
                "LOG_ACCESS_VIOLATION",
                "critico",
                "log",
                "Erro de memória: Access Violation (0xC0000005)",
                (
                    "No FIFA 14, `0xC0000005` quase sempre indica leitura de ponteiro nulo causada por "
                    "ID inexistente (`playerid`/`teamid`/`leagueid`), arquivo `.rx3`/`.dds` incompatível "
                    "ou cache `Squads*` antigo em conflito com o banco patcheado."
                ),
                (
                    "Valide IDs e elencos abaixo, limpe `Squads*` em `Documentos/FIFA 14` e, se o crash "
                    "acontecer ao entrar em partida/menu de uniformes, reverta o último patch gráfico."
                ),
                av_hits + [m for m in modules if m.endswith((".dll", ".exe", ".rx3", ".dds"))][:4],
            )
        )

    # 3. Stack Overflow (0xC00000FD)
    so_hits = _hits("0xc00000fd", "stack overflow", "stack_overflow")
    if so_hits:
        diags.append(
            _make_diag(
                "LOG_STACK_OVERFLOW",
                "critico",
                "1_julho",
                "Estouro de pilha: Stack Overflow (0xC00000FD)",
                "Costuma ocorrer por loop infinito no chaveamento de campeonatos, promoção/rebaixamento de ligas alteradas ou vínculo circular de dados.",
                "Desfaça trocas de IDs ou exclusões recentes de ligas/clubes restaurando o backup anterior.",
                so_hits,
            )
        )

    # 4. Problemas gráficos (.rx3 / .dds / .bh / DirectX)
    gfx_hits = _hits(
        ".rx3", ".dds", "kit_", "crest", "2dheads", "d3d9.dll", "dxgi.dll",
        "d3dx9", "texture", "directx", "data3.bh", ".bh", "shader", "rx3l",
    )
    if gfx_hits:
        diags.append(
            _make_diag(
                "LOG_GFX_RX3_DDS",
                "alto",
                "graficos",
                "Possível conflito em gráficos personalizados (.rx3 / .dds / .bh)",
                (
                    "Foram detectadas referências a texturas, uniformes, escudos, DirectX ou índices `.bh`. "
                    "O motor 3D do FIFA 14 pode fechar ao carregar kits `.rx3` fora do layout original."
                ),
                (
                    "Restaure o backup pré-patch dos gráficos pela aba Patch (ou regenere os índices `.bh` "
                    "caso tenha adicionado arquivos externos manualmente) e teste novamente."
                ),
                gfx_hits[:6],
            )
        )

    # 5. Erros explícitos de banco / IDs / t3db
    db_hits = _hits(
        "fifa_ng_db", "t3db", "playerid", "teamid", "leagueid", "playernames",
        "editedplayernames", "teamplayerlinks", "leagueteamlinks", "foreign key",
        "duplicate", "orphan", "null", "invalid id", "database",
    )
    if db_hits:
        diags.append(
            _make_diag(
                "LOG_DB_SCHEMA_ID",
                "alto",
                "ids",
                "Referência a erro de banco de dados / IDs no log",
                "O texto analisado aponta diretamente para tabelas internas do FIFA 14 ou falhas de integridade de IDs.",
                "Execute a checagem de Validação (F5), corrija IDs órfãos ou duplicados e reaplique o patch pelo Studio.",
                db_hits[:6],
            )
        )

    # 6. Runtime / DLLs do Windows
    rt_hits = _hits("msvcr100.dll", "msvcp100.dll", "msvcr110.dll", "xinput", "ntdll.dll", "kernel32.dll", "0xc0000409")
    if rt_hits:
        diags.append(
            _make_diag(
                "LOG_RUNTIME_DLL",
                "aviso",
                "sistema",
                "Falha registrada em DLL de sistema ou Visual C++",
                "Módulos como `msvcr100.dll` ou `ntdll.dll` aparecem quando há runtime desatualizado, overlay ativo ou corrupção indireta de memória.",
                "Feche overlays (MSI Afterburner/Discord), execute o FIFA 14 como administrador e confirme o pacote Visual C++ 2010 x86.",
                rt_hits[:6],
            )
        )

    # 7. Erro genérico sem assinatura conhecida
    if not diags and text.strip():
        diags.append(
            _make_diag(
                "LOG_SEM_ASSINATURA_EXATA",
                "info",
                "log",
                "Nenhuma assinatura clássica encontrada diretamente no texto do log",
                (
                    "O arquivo foi lido, mas não contém marcadores óbvios de 1 de julho, `0xC0000005` "
                    "ou `.rx3`. Use o diagnóstico preventivo do Modo Carreira abaixo para inspecionar o banco."
                ),
                "Se o arquivo for um `.dmp` binário do Windows, teste reproduzir o erro e verificar também as alterações recentes em Histórico/Backups.",
                error_codes[:4] + modules[:4],
            )
        )

    return diags, error_codes, modules


def analyze_crash_and_career(
    conn: sqlite3.Connection,
    *,
    log_text: str | None = None,
    log_bytes: bytes | None = None,
    log_name: str | None = None,
    log_origin: str = "upload",
    studio_data_dir: Path | None = None,
) -> dict[str, Any]:
    """Executa análise completa do log (quando enviado) + checagem preventiva do Modo Carreira."""
    career_diags, checks_ok = _compute_career_health(conn)
    log_diags: list[dict[str, Any]] = []
    cited_ids: list[dict[str, Any]] = []
    log_meta: dict[str, Any] | None = None

    raw_text = ""
    raw_size = 0
    if log_bytes is not None:
        raw_size = len(log_bytes)
        raw_text = extract_text_from_log_bytes(log_bytes)
    elif log_text is not None:
        raw_text = log_text
        raw_size = len(log_text.encode("utf-8", errors="ignore"))

    if raw_text.strip() or log_name:
        sig_diags, error_codes, modules = _analyze_log_signatures(raw_text)
        cited_ids, id_diags = _cross_check_log_ids(conn, raw_text)
        log_diags.extend(sig_diags)
        log_diags.extend(id_diags)
        log_meta = {
            "origem": log_origin,
            "nome": log_name or "texto_colado.txt",
            "tamanho_bytes": raw_size,
            "linhas_lidas": len(raw_text.splitlines()),
            "codigos_erro": error_codes,
            "modulos": modules,
        }

    all_diags = log_diags + career_diags
    all_diags.sort(key=lambda d: (SEVERITY_ORDER.get(d["severidade"], 9), d["categoria"]))

    detected_logs = discover_crash_logs(conn, studio_data_dir=studio_data_dir)
    docs_dir = detect_documents_fifa_dir()
    squads_count = len(list_squad_files(docs_dir))

    criticos = sum(1 for d in all_diags if d["severidade"] in ("critico", "alto"))
    avisos = sum(1 for d in all_diags if d["severidade"] in ("aviso", "info"))
    corrigiveis = sum(1 for d in all_diags if d.get("corrigivel"))

    return {
        "resumo": {
            "risco_geral": _risk_level(all_diags),
            "total_diagnosticos": len(all_diags),
            "criticos": criticos,
            "avisos": avisos,
            "corrigiveis": corrigiveis,
            "checagens_ok": checks_ok,
            "arquivos_log_encontrados": len(detected_logs),
            "squads_em_cache": squads_count,
        },
        "diagnosticos": all_diags,
        "ids_citados_no_log": cited_ids,
        "logs_detectados": detected_logs,
        "log_analisado": log_meta,
    }


def apply_career_auto_fixes(
    conn: sqlite3.Connection,
    codes: list[str] | None = None,
    studio_data_dir: Path | None = None,
) -> dict[str, Any]:
    """Aplica correções automáticas seguras e reversíveis para erros do Modo Carreira."""
    requested = (
        [c for c in dict.fromkeys(codes) if c in AUTO_FIX_SPECS]
        if codes
        else list(AUTO_FIX_SPECS.keys())
    )
    requested_set = set(requested)

    undo_ops: list[dict[str, Any]] = []
    fixed_counts: dict[str, int] = {}
    ignored: list[str] = []
    resumo_acoes: list[str] = []

    if codes:
        for c in dict.fromkeys(codes):
            if c not in AUTO_FIX_SPECS:
                ignored.append(c)

    player_cols = _table_columns(conn, "players") if _table_columns(conn, "players") else set()
    tpl_cols = _table_columns(conn, "teamplayerlinks") if _table_exists(conn, "teamplayerlinks") else set()
    team_cols = _table_columns(conn, "teams") if _table_exists(conn, "teams") else set()
    league_cols = _table_columns(conn, "leagues") if _table_exists(conn, "leagues") else set()

    def _row_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {k: row[k] for k in row.keys()}

    def _add_count(code: str, n: int) -> None:
        if n > 0:
            fixed_counts[code] = fixed_counts.get(code, 0) + n

    # 1. Vínculos órfãos em teamplayerlinks
    if "TPL_PLAYER_ORFAO" in requested_set and tpl_cols:
        orphans = conn.execute(
            """
            SELECT tpl.* FROM teamplayerlinks tpl
            LEFT JOIN players p ON p.playerid = tpl.playerid
            WHERE p.playerid IS NULL
            """
        ).fetchall()
        for row in orphans:
            undo_ops.append({"op": "restore_deleted", "table": "teamplayerlinks", "row": _row_dict(row)})
            conn.execute(
                "DELETE FROM teamplayerlinks WHERE artificialkey = ?",
                (row["artificialkey"],),
            )
        if orphans:
            _add_count("TPL_PLAYER_ORFAO", len(orphans))
            resumo_acoes.append(f"{len(orphans)} vínculo(s) órfão(s) removido(s) de teamplayerlinks.")

    # 2. Jogadores em múltiplos clubes (mantém capitão ou primeiro vínculo)
    if "JOGADOR_MULTIPLOS_CLUBES" in requested_set and tpl_cols:
        dup_pids = conn.execute(
            """
            SELECT playerid FROM teamplayerlinks
            GROUP BY playerid
            HAVING COUNT(DISTINCT teamid) > 1
            """
        ).fetchall()
        removed = 0
        for dr in dup_pids:
            links = conn.execute(
                """
                SELECT * FROM teamplayerlinks
                WHERE playerid = ?
                ORDER BY is_captain DESC, artificialkey ASC
                """,
                (dr["playerid"],),
            ).fetchall()
            for extra in links[1:]:
                undo_ops.append({"op": "restore_deleted", "table": "teamplayerlinks", "row": _row_dict(extra)})
                conn.execute(
                    "DELETE FROM teamplayerlinks WHERE artificialkey = ?",
                    (extra["artificialkey"],),
                )
                removed += 1
        if removed:
            _add_count("JOGADOR_MULTIPLOS_CLUBES", removed)
            resumo_acoes.append(f"{removed} vínculo(s) duplicado(s) de jogador em múltiplos clubes removido(s).")

    # 3. Contratos inválidos (< 2013 ou > 2026) -> 2016
    if "CONTRATO_INVALIDO_JULHO" in requested_set and player_cols:
        rows = conn.execute(
            """
            SELECT * FROM players
            WHERE contractvaliduntil IS NULL OR contractvaliduntil < 2013 OR contractvaliduntil > 2026
            """
        ).fetchall()
        for row in rows:
            undo_ops.append(
                {
                    "op": "restore_updated",
                    "table": "players",
                    "pk_col": "playerid",
                    "pk_val": row["playerid"],
                    "row": _row_dict(row),
                }
            )
            new_raw = _update_raw_json(row["raw_json"], {"contractvaliduntil": 2016})
            if "is_modified" in player_cols:
                conn.execute(
                    "UPDATE players SET contractvaliduntil = 2016, is_modified = 1, raw_json = ? WHERE playerid = ?",
                    (new_raw, row["playerid"]),
                )
            else:
                conn.execute(
                    "UPDATE players SET contractvaliduntil = 2016, raw_json = ? WHERE playerid = ?",
                    (new_raw, row["playerid"]),
                )
        if rows:
            _add_count("CONTRATO_INVALIDO_JULHO", len(rows))
            resumo_acoes.append(f"{len(rows)} contrato(s) inválido(s) ajustado(s) para 2016.")

    # 4. Datas de nascimento extremas (< 15 ou > 50 anos em 2013-09-01)
    if "IDADE_EXTREMA_CARREIRA" in requested_set and player_cols:
        bdate_rows = conn.execute("SELECT * FROM players").fetchall()
        safe_young = _date_to_ea_days(date(1993, 6, 15))  # ~20 anos em 2013
        safe_old = _date_to_ea_days(date(1975, 6, 15))    # ~38 anos em 2013
        fixed_age = 0
        for row in bdate_rows:
            age = _age_in_fifa14(int(row["birthdate"] or 0))
            if age is None or age < 15 or age > 50:
                target_bdate = safe_old if (age is not None and age > 50) else safe_young
                undo_ops.append(
                    {
                        "op": "restore_updated",
                        "table": "players",
                        "pk_col": "playerid",
                        "pk_val": row["playerid"],
                        "row": _row_dict(row),
                    }
                )
                new_raw = _update_raw_json(row["raw_json"], {"birthdate": target_bdate})
                if "is_modified" in player_cols:
                    conn.execute(
                        "UPDATE players SET birthdate = ?, is_modified = 1, raw_json = ? WHERE playerid = ?",
                        (target_bdate, new_raw, row["playerid"]),
                    )
                else:
                    conn.execute(
                        "UPDATE players SET birthdate = ?, raw_json = ? WHERE playerid = ?",
                        (target_bdate, new_raw, row["playerid"]),
                    )
                fixed_age += 1
        if fixed_age:
            _add_count("IDADE_EXTREMA_CARREIRA", fixed_age)
            resumo_acoes.append(f"{fixed_age} data(s) de nascimento extrema(s) ajustada(s) para faixa segura.")

    # 5. Referências quebradas de playernames -> nameid 0 (garantindo linha 0 se ausente)
    if "PLAYERNAME_REFERENCIA_QUEBRADA" in requested_set and player_cols and _table_exists(conn, "playernames"):
        has_zero = conn.execute("SELECT 1 FROM playernames WHERE nameid = 0").fetchone()
        if has_zero is not None:
            bad_names = conn.execute(
                """
                SELECT p.* FROM players p
                WHERE NOT EXISTS (SELECT 1 FROM playernames fn WHERE fn.nameid = p.firstnameid)
                   OR NOT EXISTS (SELECT 1 FROM playernames ln WHERE ln.nameid = p.lastnameid)
                """
            ).fetchall()
            fixed_names = 0
            for row in bad_names:
                fn_ok = conn.execute(
                    "SELECT 1 FROM playernames WHERE nameid = ?", (row["firstnameid"],)
                ).fetchone() is not None
                ln_ok = conn.execute(
                    "SELECT 1 FROM playernames WHERE nameid = ?", (row["lastnameid"],)
                ).fetchone() is not None
                new_fn = row["firstnameid"] if fn_ok else 0
                new_ln = row["lastnameid"] if ln_ok else 0
                undo_ops.append(
                    {
                        "op": "restore_updated",
                        "table": "players",
                        "pk_col": "playerid",
                        "pk_val": row["playerid"],
                        "row": _row_dict(row),
                    }
                )
                new_raw = _update_raw_json(row["raw_json"], {"firstnameid": new_fn, "lastnameid": new_ln})
                if "is_modified" in player_cols:
                    conn.execute(
                        "UPDATE players SET firstnameid = ?, lastnameid = ?, is_modified = 1, raw_json = ? WHERE playerid = ?",
                        (new_fn, new_ln, new_raw, row["playerid"]),
                    )
                else:
                    conn.execute(
                        "UPDATE players SET firstnameid = ?, lastnameid = ?, raw_json = ? WHERE playerid = ?",
                        (new_fn, new_ln, new_raw, row["playerid"]),
                    )
                fixed_names += 1
            if fixed_names:
                _add_count("PLAYERNAME_REFERENCIA_QUEBRADA", fixed_names)
                resumo_acoes.append(f"{fixed_names} referência(s) quebrada(s) de nome redefinida(s) para 0.")

    # 6. Ligas com nível fora de 1..10 ou nome vazio (ID inválido não é alterado automaticamente)
    if "LIGA_ID_OU_NIVEL_INVALIDO" in requested_set and league_cols:
        bad_lgs = conn.execute(
            """
            SELECT * FROM leagues
            WHERE (leagueid > 0 AND leagueid <= ?)
              AND (TRIM(COALESCE(leaguename, '')) = '' OR level < 1 OR level > 10)
            """,
            (MAX_SAFE_LEAGUE_ID,),
        ).fetchall()
        for row in bad_lgs:
            new_name = str(row["leaguename"] or "").strip() or f"Liga {row['leagueid']}"
            raw_level = int(row["level"] if row["level"] is not None else 1)
            new_level = max(1, min(10, raw_level))
            undo_ops.append(
                {
                    "op": "restore_updated",
                    "table": "leagues",
                    "pk_col": "leagueid",
                    "pk_val": row["leagueid"],
                    "row": _row_dict(row),
                }
            )
            new_raw = _update_raw_json(row["raw_json"], {"leaguename": new_name, "level": new_level})
            if "is_modified" in league_cols:
                conn.execute(
                    "UPDATE leagues SET leaguename = ?, level = ?, is_modified = 1, raw_json = ? WHERE leagueid = ?",
                    (new_name, new_level, new_raw, row["leagueid"]),
                )
            else:
                conn.execute(
                    "UPDATE leagues SET leaguename = ?, level = ?, raw_json = ? WHERE leagueid = ?",
                    (new_name, new_level, new_raw, row["leagueid"]),
                )
        if bad_lgs:
            _add_count("LIGA_ID_OU_NIVEL_INVALIDO", len(bad_lgs))
            resumo_acoes.append(f"{len(bad_lgs)} liga(s) ajustada(s) (nome/nível 1–10).")

    # 7. Clubes apontando para liga inexistente -> limpa leagueid (NULL)
    if "CLUBE_LIGA_INEXISTENTE" in requested_set and team_cols and league_cols:
        orphan_teams = conn.execute(
            """
            SELECT t.* FROM teams t
            LEFT JOIN leagues l ON l.leagueid = t.leagueid
            WHERE typeof(t.leagueid) = 'integer' AND t.leagueid > 0 AND l.leagueid IS NULL
            """
        ).fetchall()
        for row in orphan_teams:
            undo_ops.append(
                {
                    "op": "restore_updated",
                    "table": "teams",
                    "pk_col": "teamid",
                    "pk_val": row["teamid"],
                    "row": _row_dict(row),
                }
            )
            new_raw = _update_raw_json(row["raw_json"], {"leagueid": None})
            if "is_modified" in team_cols:
                conn.execute(
                    "UPDATE teams SET leagueid = NULL, is_modified = 1, raw_json = ? WHERE teamid = ?",
                    (new_raw, row["teamid"]),
                )
            else:
                conn.execute(
                    "UPDATE teams SET leagueid = NULL, raw_json = ? WHERE teamid = ?",
                    (new_raw, row["teamid"]),
                )
        if orphan_teams:
            _add_count("CLUBE_LIGA_INEXISTENTE", len(orphan_teams))
            resumo_acoes.append(f"{len(orphan_teams)} clube(s) desvinculado(s) de liga inexistente.")

    # 8. Clubes com elenco sem goleiro -> promove atleta com maior gkreflexes (desempate: menor overall)
    if "CLUBE_SEM_GOLEIRO" in requested_set and team_cols and tpl_cols and player_cols:
        no_gk_teams = conn.execute(
            """
            SELECT t.teamid, t.teamname FROM teams t
            WHERE EXISTS (SELECT 1 FROM teamplayerlinks tpl WHERE tpl.teamid = t.teamid)
              AND NOT EXISTS (
                  SELECT 1 FROM teamplayerlinks tpl
                  JOIN players p ON p.playerid = tpl.playerid
                  WHERE tpl.teamid = t.teamid AND p.preferredposition1 = 0
              )
            """
        ).fetchall()
        fixed_gk = 0
        for tr in no_gk_teams:
            cand = conn.execute(
                """
                SELECT p.* FROM teamplayerlinks tpl
                JOIN players p ON p.playerid = tpl.playerid
                WHERE tpl.teamid = ?
                ORDER BY p.gkreflexes DESC, p.overallrating ASC, p.playerid ASC
                LIMIT 1
                """,
                (tr["teamid"],),
            ).fetchone()
            if cand is None:
                continue
            undo_ops.append(
                {
                    "op": "restore_updated",
                    "table": "players",
                    "pk_col": "playerid",
                    "pk_val": cand["playerid"],
                    "row": _row_dict(cand),
                }
            )
            new_raw = _update_raw_json(cand["raw_json"], {"preferredposition1": 0})
            if "is_modified" in player_cols:
                conn.execute(
                    "UPDATE players SET preferredposition1 = 0, is_modified = 1, raw_json = ? WHERE playerid = ?",
                    (new_raw, cand["playerid"]),
                )
            else:
                conn.execute(
                    "UPDATE players SET preferredposition1 = 0, raw_json = ? WHERE playerid = ?",
                    (new_raw, cand["playerid"]),
                )
            fixed_gk += 1
        if fixed_gk:
            _add_count("CLUBE_SEM_GOLEIRO", fixed_gk)
            resumo_acoes.append(f"{fixed_gk} jogador(es) definido(s) como goleiro (GOL) em clubes sem goleiro.")

    # 9. Camisas duplicadas no mesmo clube -> renumera duplicatas para próximo número livre (1..99)
    if "CAMISA_DUPLICADA_CLUBE" in requested_set and tpl_cols:
        dup_teams = conn.execute(
            """
            SELECT DISTINCT teamid FROM teamplayerlinks
            GROUP BY teamid, jerseynumber
            HAVING COUNT(*) > 1
            """
        ).fetchall()
        renumbered = 0
        for tr in dup_teams:
            tid = tr["teamid"]
            links = conn.execute(
                """
                SELECT * FROM teamplayerlinks
                WHERE teamid = ?
                ORDER BY is_captain DESC, artificialkey ASC
                """,
                (tid,),
            ).fetchall()
            used: set[int] = set()
            for lr in links:
                num = int(lr["jerseynumber"] or 1)
                if num not in used and 1 <= num <= 99:
                    used.add(num)
                    continue
                new_num = next((n for n in range(1, 100) if n not in used), None)
                if new_num is None:
                    continue
                used.add(new_num)
                undo_ops.append(
                    {
                        "op": "restore_updated",
                        "table": "teamplayerlinks",
                        "pk_col": "artificialkey",
                        "pk_val": lr["artificialkey"],
                        "row": _row_dict(lr),
                    }
                )
                new_raw = _update_raw_json(lr["raw_json"], {"jerseynumber": new_num})
                conn.execute(
                    "UPDATE teamplayerlinks SET jerseynumber = ?, raw_json = ? WHERE artificialkey = ?",
                    (new_num, new_raw, lr["artificialkey"]),
                )
                renumbered += 1
        if renumbered:
            _add_count("CAMISA_DUPLICADA_CLUBE", renumbered)
            resumo_acoes.append(f"{renumbered} camisa(s) duplicada(s) renumerada(s).")

    total_alteracoes = len(undo_ops)
    undo_id: int | None = None
    if undo_ops:
        summary = f"Correção automática Modo Carreira ({total_alteracoes} alteração(ões))"
        undo_id = record_undo(
            conn,
            action="crash_autofix",
            entity_type="project",
            entity_id=None,
            summary=summary,
            snapshot={"ops": undo_ops, "codes": list(fixed_counts.keys())},
        )
        if _table_exists(conn, "audit_log"):
            conn.execute(
                """
                INSERT INTO audit_log (action, entity_type, message, details_json)
                VALUES ('correcao_automatica_carreira', 'project', ?, ?)
                """,
                (
                    summary,
                    json.dumps(
                        {"corrigidos": fixed_counts, "resumo_acoes": resumo_acoes},
                        ensure_ascii=False,
                    ),
                ),
            )
        conn.commit()

    analise = analyze_crash_and_career(conn, studio_data_dir=studio_data_dir)
    return {
        "corrigidos": fixed_counts,
        "ignorados": ignored,
        "total_alteracoes": total_alteracoes,
        "resumo_acoes": resumo_acoes,
        "undo_id": undo_id,
        "analise": analise,
    }
