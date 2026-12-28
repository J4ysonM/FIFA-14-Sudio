"""Geração procedural de jogadores coerentes para o FIFA 14 Studio.

Regras de consistência por posição (códigos padrão FIFA 14: 0..27):
  - Goleiro (0): atributos GK altos (próximos do overall); atributos de linha baixos (15..45).
  - Zagueiros (1, 4, 5, 6): marking, standingtackle, slidingtackle, interceptions, strength e jumping altos.
  - Laterais / Alas (2, 3, 7, 8): acceleration, sprintspeed, crossing, stamina e tackling equilibrados.
  - Volantes (9, 10, 11): interceptions, stamina, shortpassing, longpassing, standingtackle altos.
  - Meias centrais / Armadores (13, 14, 15, 17, 18, 19): shortpassing, vision, ballcontrol, dribbling e reactions altos.
  - Pontas / Meias abertos (12, 16, 23, 27): acceleration, sprintspeed, dribbling, agility, crossing e curve altos.
  - Atacantes (20, 21, 22, 24, 25, 26): finishing, shotpower, headingaccuracy, reactions, ballcontrol e sprintspeed altos.

Todos os valores finais respeitam estritamente os limites de `validator.RANGE_RULES`.
"""

from __future__ import annotations

import datetime
import random
import sqlite3
from typing import Any

from backend.app.services.validator import ATTRIBUTE_COLUMNS, RANGE_RULES

# Faixas oficiais por nível
LEVEL_PROFILES: dict[str, dict[str, tuple[int, int]]] = {
    "promessa": {
        "idade": (17, 20),
        "overall": (60, 72),
        "potential": (78, 90),
    },
    "rotacao": {
        "idade": (21, 28),
        "overall": (68, 78),
        "potential": (74, 82),
    },
    "estrela": {
        "idade": (24, 32),
        "overall": (82, 93),
        "potential": (84, 95),
    },
}

# Data de referência do FIFA 14 (época 2013-2014) para cálculo realista de birthdate
EA_EPOCH = datetime.date(1582, 10, 14)
DEFAULT_SEASON_DATE = datetime.date(2013, 9, 1)

# Pools de nomes típicos por ID de nação FIFA 14 (com fallback genérico)
NAMES_BY_NATION: dict[int, tuple[list[str], list[str]]] = {
    54: (  # Brasil
        ["Gabriel", "Lucas", "Mateus", "Rafael", "Gustavo", "Felipe", "Bruno", "Caio", "Henrique", "Vinicius", "Thiago", "Diego"],
        ["Silva", "Santos", "Oliveira", "Souza", "Rodrigues", "Ferreira", "Almeida", "Costa", "Pereira", "Carvalho", "Ribeiro", "Mendes"],
    ),
    52: (  # Argentina
        ["Mateo", "Santiago", "Nicolas", "Lautaro", "Tomas", "Agustin", "Franco", "Facundo", "Joaquin", "Ignacio", "Lucas", "Emiliano"],
        ["Gomez", "Fernandez", "Lopez", "Martinez", "Perez", "Gonzalez", "Romero", "Diaz", "Alvarez", "Torres", "Ruiz", "Molina"],
    ),
    45: (  # Espanha
        ["Iker", "Alvaro", "Sergio", "David", "Pablo", "Carlos", "Hugo", "Adrian", "Daniel", "Jordi", "Marcos", "Alejandro"],
        ["Garcia", "Martinez", "Lopez", "Sanchez", "Rodriguez", "Fernandez", "Ruiz", "Moreno", "Navarro", "Torres", "Ramos", "Serrano"],
    ),
    14: (  # Inglaterra
        ["Harry", "Jack", "Oliver", "James", "George", "Charlie", "Jordan", "Daniel", "Luke", "Callum", "Adam", "Ben"],
        ["Smith", "Jones", "Taylor", "Brown", "Williams", "Wilson", "Evans", "Walker", "Wright", "Green", "Hall", "Clarke"],
    ),
    18: (  # França
        ["Lucas", "Hugo", "Antoine", "Theo", "Mathieu", "Alexandre", "Julien", "Romain", "Corentin", "Florian", "Paul", "Maxime"],
        ["Martin", "Bernard", "Dubois", "Thomas", "Robert", "Richard", "Petit", "Durand", "Leroy", "Moreau", "Simon", "Laurent"],
    ),
    21: (  # Alemanha
        ["Jonas", "Lukas", "Maximilian", "Felix", "Timo", "Leon", "Julian", "Florian", "Niklas", "Marco", "Stefan", "Tobias"],
        ["Muller", "Schmidt", "Schneider", "Fischer", "Weber", "Meyer", "Wagner", "Becker", "Schulz", "Hoffmann", "Koch", "Richter"],
    ),
    27: (  # Itália
        ["Lorenzo", "Matteo", "Alessandro", "Marco", "Federico", "Andrea", "Davide", "Simone", "Luca", "Nicola", "Filippo", "Giacomo"],
        ["Rossi", "Russo", "Ferrari", "Esposito", "Bianchi", "Romano", "Colombo", "Ricci", "Marino", "Greco", "Bruno", "Galli"],
    ),
    38: (  # Portugal
        ["Tiago", "Diogo", "Joao", "Pedro", "Miguel", "Rui", "Bruno", "Andre", "Bernardo", "Nuno", "Ricardo", "Goncalo"],
        ["Silva", "Santos", "Ferreira", "Pereira", "Oliveira", "Costa", "Rodrigues", "Martins", "Jesus", "Sousa", "Fernandes", "Goncalves"],
    ),
}

DEFAULT_NAMES: tuple[list[str], list[str]] = (
    ["Lucas", "Daniel", "Marco", "David", "Alex", "Victor", "Adrian", "Martin", "Samuel", "Leo"],
    ["Silva", "Costa", "Lopez", "Novak", "Keller", "Santos", "Berg", "Moretti", "Haddad", "Vargas"],
)

# Atributos-chave por grupo posicional (deltas relativos ao overall alvo)
POSITION_GROUPS: dict[str, set[int]] = {
    "gk": {0},
    "cb": {1, 4, 5, 6},
    "fb": {2, 3, 7, 8},
    "cdm": {9, 10, 11},
    "cm": {13, 14, 15, 17, 18, 19},
    "wing": {12, 16, 23, 27},
    "st": {20, 21, 22, 24, 25, 26},
}


def _position_group(posicao: int) -> str:
    for group, codes in POSITION_GROUPS.items():
        if posicao in codes:
            return group
    return "cm"


def _clamp_attr(attr: str, value: int) -> int:
    low, high, _ = RANGE_RULES[attr]
    return max(low, min(high, value))


def age_to_ea_birthdate(idade: int, rng: random.Random | None = None) -> int:
    """Converte idade (anos) no inteiro `birthdate` do FIFA 14 (dias desde 1582-10-14)."""
    r = rng or random
    birth_year = DEFAULT_SEASON_DATE.year - idade
    month = r.randint(1, 12)
    day = r.randint(1, 28)
    dob = datetime.date(birth_year, month, day)
    return (dob - EA_EPOCH).days


def _resolve_nation_id(nacionalidade: int | str, conn: sqlite3.Connection | None = None) -> tuple[int, str | None]:
    """Aceita ID numérico ou nome da nação (case-insensitive) quando há conexão."""
    if isinstance(nacionalidade, int):
        nome = None
        if conn is not None:
            row = conn.execute(
                "SELECT nationname FROM nations WHERE nationid = ?", (nacionalidade,)
            ).fetchone()
            nome = row["nationname"] if row else None
        return nacionalidade, nome

    raw = str(nacionalidade).strip()
    if raw.isdigit():
        return _resolve_nation_id(int(raw), conn)

    if conn is not None:
        row = conn.execute(
            "SELECT nationid, nationname FROM nations WHERE LOWER(nationname) = LOWER(?) LIMIT 1",
            (raw,),
        ).fetchone()
        if row:
            return int(row["nationid"]), str(row["nationname"])

    # Aliases pt-BR mais comuns para uso sem consulta ao banco
    aliases = {
        "brasil": 54,
        "brazil": 54,
        "argentina": 52,
        "espanha": 45,
        "spain": 45,
        "inglaterra": 14,
        "england": 14,
        "franca": 18,
        "frança": 18,
        "france": 18,
        "alemanha": 21,
        "germany": 21,
        "italia": 27,
        "itália": 27,
        "italy": 27,
        "portugal": 38,
    }
    return aliases.get(raw.lower(), 54), raw


def _suggest_name(nation_id: int, rng: random.Random) -> tuple[str, str]:
    firsts, lasts = NAMES_BY_NATION.get(nation_id, DEFAULT_NAMES)
    return rng.choice(firsts), rng.choice(lasts)


def _generate_attributes(
    overall: int,
    posicao: int,
    estilo: str | None,
    rng: random.Random,
) -> dict[str, int]:
    """Gera os 29 atributos principais com coerência posicional e variação por estilo."""
    group = _position_group(posicao)
    attrs: dict[str, int] = {}

    if group == "gk":
        # Goleiro: atributos GK ancorados no overall; linha propositalmente baixa
        for col in ATTRIBUTE_COLUMNS:
            if col.startswith("gk"):
                attrs[col] = _clamp_attr(col, overall + rng.randint(-4, 5))
            elif col in ("reactions", "jumping", "strength"):
                attrs[col] = _clamp_attr(col, overall + rng.randint(-12, -2))
            elif col in ("balance", "stamina", "agility", "sprintspeed", "acceleration"):
                attrs[col] = _clamp_attr(col, rng.randint(32, 58))
            else:
                attrs[col] = _clamp_attr(col, rng.randint(15, 38))
        return attrs

    # Jogadores de linha: GK sempre baixo
    high_set: set[str]
    mid_set: set[str]

    if group == "cb":
        high_set = {"marking", "standingtackle", "slidingtackle", "interceptions", "strength", "jumping", "headingaccuracy"}
        mid_set = {"reactions", "stamina", "shortpassing", "longpassing", "sprintspeed"}
    elif group == "fb":
        high_set = {"acceleration", "sprintspeed", "stamina", "crossing", "standingtackle", "slidingtackle"}
        mid_set = {"marking", "interceptions", "dribbling", "ballcontrol", "shortpassing", "agility"}
    elif group == "cdm":
        high_set = {"interceptions", "stamina", "shortpassing", "longpassing", "standingtackle", "strength"}
        mid_set = {"marking", "slidingtackle", "reactions", "ballcontrol", "vision", "shotpower"}
    elif group == "cm":
        high_set = {"shortpassing", "longpassing", "vision", "ballcontrol", "dribbling", "reactions"}
        mid_set = {"stamina", "agility", "longshots", "curve", "interceptions", "freekickaccuracy"}
    elif group == "wing":
        high_set = {"acceleration", "sprintspeed", "dribbling", "agility", "crossing", "ballcontrol"}
        mid_set = {"finishing", "curve", "vision", "shortpassing", "balance", "stamina"}
    else:  # st
        high_set = {"finishing", "shotpower", "headingaccuracy", "reactions", "ballcontrol", "sprintspeed"}
        mid_set = {"acceleration", "dribbling", "jumping", "strength", "longshots", "agility"}

    # Bônus opcional de estilo de jogo
    estilo_boost: set[str] = set()
    if estilo:
        e = estilo.strip().lower()
        if any(k in e for k in ("veloc", "rapid", "speed")):
            estilo_boost = {"acceleration", "sprintspeed", "agility"}
        elif any(k in e for k in ("finaliz", "artilh", "matador")):
            estilo_boost = {"finishing", "shotpower", "headingaccuracy"}
        elif any(k in e for k in ("tecnic", "drible", "habil")):
            estilo_boost = {"dribbling", "ballcontrol", "curve", "vision"}
        elif any(k in e for k in ("fisic", "forte", "força", "aereo")):
            estilo_boost = {"strength", "jumping", "stamina", "headingaccuracy"}
        elif any(k in e for k in ("marc", "defes", "xerife")):
            estilo_boost = {"marking", "standingtackle", "slidingtackle", "interceptions"}

    for col in ATTRIBUTE_COLUMNS:
        if col.startswith("gk"):
            attrs[col] = _clamp_attr(col, rng.randint(5, 16))
        elif col in high_set:
            val = overall + rng.randint(0, 7)
            if col in estilo_boost:
                val += 4
            attrs[col] = _clamp_attr(col, val)
        elif col in mid_set:
            val = overall + rng.randint(-9, 2)
            if col in estilo_boost:
                val += 4
            attrs[col] = _clamp_attr(col, val)
        else:
            val = overall + rng.randint(-26, -8)
            if col in estilo_boost:
                val += 5
            attrs[col] = _clamp_attr(col, val)

    return attrs


def _generate_body(posicao: int, rng: random.Random) -> tuple[int, int]:
    """Gera altura (150..210) e peso (50..120) coerentes com a posição."""
    group = _position_group(posicao)
    if group == "gk":
        h = rng.randint(186, 198)
        w = rng.randint(78, 92)
    elif group == "cb":
        h = rng.randint(183, 195)
        w = rng.randint(78, 92)
    elif group == "st":
        h = rng.randint(176, 191)
        w = rng.randint(70, 86)
    elif group in ("wing", "fb"):
        h = rng.randint(168, 181)
        w = rng.randint(64, 76)
    else:
        h = rng.randint(172, 185)
        w = rng.randint(67, 80)
    return _clamp_attr("height", h), _clamp_attr("weight", w)


def generate_player(
    nacionalidade: int | str = 54,
    posicao: int = 25,
    idade: int | None = None,
    nivel: str = "promessa",
    estilo_opcional: str | None = None,
    overall_override: int | None = None,
    potential_override: int | None = None,
    seed: int | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Gera um jogador completo (NÃO gravado no banco) pronto para revisão ou commit."""
    nivel_key = nivel.strip().lower()
    if nivel_key not in LEVEL_PROFILES:
        raise ValueError(
            f"Nível inválido: '{nivel}'. Valores aceitos: promessa, rotacao, estrela."
        )

    pos_low, pos_high, _ = RANGE_RULES["preferredposition1"]
    if not (pos_low <= int(posicao) <= pos_high):
        raise ValueError(f"Posição inválida: {posicao}. Use um valor entre {pos_low} e {pos_high}.")

    rng = random.Random(seed)
    profile = LEVEL_PROFILES[nivel_key]
    nation_id, nation_name = _resolve_nation_id(nacionalidade, conn)

    if idade is None:
        idade_final = rng.randint(*profile["idade"])
    else:
        idade_final = max(15, min(42, int(idade)))

    if overall_override is not None:
        overall = _clamp_attr("overallrating", int(overall_override))
    else:
        overall = rng.randint(*profile["overall"])

    if potential_override is not None:
        potential = _clamp_attr("potential", max(overall, int(potential_override)))
    else:
        pot_low, pot_high = profile["potential"]
        potential = _clamp_attr("potential", max(overall, rng.randint(pot_low, pot_high)))

    firstname, lastname = _suggest_name(nation_id, rng)
    height, weight = _generate_body(int(posicao), rng)
    preferredfoot = 1 if rng.random() < 0.72 else 2
    weakfoot = rng.randint(2, 5)
    skillmoves = 0 if int(posicao) == 0 else (rng.randint(3, 4) if nivel_key == "estrela" else rng.randint(1, 3))
    intl_rep = 1 if nivel_key == "promessa" else (2 if nivel_key == "rotacao" else rng.randint(3, 5))

    attrs = _generate_attributes(overall, int(posicao), estilo_opcional, rng)

    return {
        "firstname": firstname,
        "lastname": lastname,
        "commonname": "",
        "nome_completo": f"{firstname} {lastname}",
        "nationality": nation_id,
        "nacionalidade_nome": nation_name or str(nation_id),
        "idade": idade_final,
        "birthdate": age_to_ea_birthdate(idade_final, rng),
        "nivel": nivel_key,
        "estilo": estilo_opcional,
        "preferredposition1": int(posicao),
        "preferredposition2": -1,
        "preferredposition3": -1,
        "preferredposition4": -1,
        "overallrating": overall,
        "potential": potential,
        "preferredfoot": preferredfoot,
        "height": height,
        "weight": weight,
        "weakfootabilitytypecode": weakfoot,
        "skillmoves": skillmoves,
        "internationalrep": intl_rep,
        "headassetid": 0,
        "headclasscode": 0,
        "hairtypecode": rng.randint(1, 60),
        "contractvaliduntil": 2016 + rng.randint(0, 3),
        **attrs,
    }


def generate_batch(
    quantidade: int,
    distribuicao: dict[str, int] | None = None,
    nacionalidade: int | str | None = None,
    posicao: int | None = None,
    estilo_opcional: str | None = None,
    seed: int | None = None,
    conn: sqlite3.Connection | None = None,
) -> list[dict[str, Any]]:
    """Gera N jogadores respeitando os percentuais de `distribuicao` (sem gravar)."""
    if quantidade < 1 or quantidade > 500:
        raise ValueError("A quantidade deve estar entre 1 e 500 jogadores.")

    dist = distribuicao or {"promessa": 40, "rotacao": 40, "estrela": 20}
    valid_keys = [k for k in ("promessa", "rotacao", "estrela") if dist.get(k, 0) > 0]
    if not valid_keys:
        raise ValueError("A distribuição deve ter pelo menos um nível com peso maior que zero.")

    total_peso = sum(int(dist[k]) for k in valid_keys)
    counts: dict[str, int] = {}
    allocated = 0
    for idx, k in enumerate(valid_keys):
        if idx == len(valid_keys) - 1:
            counts[k] = quantidade - allocated
        else:
            c = round((int(dist[k]) / total_peso) * quantidade)
            counts[k] = max(0, min(quantidade - allocated, c))
            allocated += counts[k]

    rng = random.Random(seed)
    nations_pool = list(NAMES_BY_NATION.keys())
    positions_pool = [0, 3, 5, 7, 10, 14, 16, 18, 23, 25, 27]

    players: list[dict[str, Any]] = []
    for nivel_key, count in counts.items():
        for _ in range(count):
            nat = nacionalidade if nacionalidade is not None else rng.choice(nations_pool)
            pos = posicao if posicao is not None else rng.choice(positions_pool)
            players.append(
                generate_player(
                    nacionalidade=nat,
                    posicao=pos,
                    nivel=nivel_key,
                    estilo_opcional=estilo_opcional,
                    seed=rng.randint(0, 10_000_000),
                    conn=conn,
                )
            )
    return players
