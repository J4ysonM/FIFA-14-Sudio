"""Serviço para leitura, edição em projeto e gravação segura de nomes nos arquivos de idioma do FIFA 14.

Arquivos alvo: `Game/data/loc/<lang>.db` (ex.: `por_br.db`, `eng_us.db`, `spa_es.db`).
Toda leitura e escrita binária passa por `t3db_bridge` (`fifa-t3db`), preservando Huffman/CRC.
As alterações ficam isoladas na tabela auxiliar `lang_overrides` do SQLite do projeto até
serem aplicadas com backup e rollback via `apply_patch_to_game` ou diretamente pela aba Idioma.
"""

from __future__ import annotations

import json
import re
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

from backend.app.services.t3db_bridge import T3DBError, apply_batch, read_table

_LANG_NAME_MAP: dict[str, str] = {
    "por_br": "Português (Brasil)",
    "por_pt": "Português (Portugal)",
    "eng_us": "Inglês (EUA)",
    "eng_gb": "Inglês (Reino Unido)",
    "spa_es": "Espanhol (Espanha)",
    "spa_mx": "Espanhol (México)",
    "fra_fr": "Francês",
    "ita_it": "Italiano",
    "ger_de": "Alemão",
    "dut_nl": "Holandês",
    "pol_pl": "Polonês",
    "rus_ru": "Russo",
    "cze_cz": "Tcheco",
    "hun_hu": "Húngaro",
    "swe_se": "Sueco",
    "nor_no": "Norueguês",
    "dan_dk": "Dinamarquês",
    "kor_kr": "Coreano",
    "jpn_jp": "Japonês",
    "ara_sa": "Árabe",
    "chi_hk": "Chinês",
}

_CLUB_KEY_RE = re.compile(r"^TeamName(?:_Abbr(\d+))?_(\d+)$", re.IGNORECASE)
_LEAGUE_KEY_RE = re.compile(r"^LeagueName(?:_Abbr(\d+))?_(\d+)$", re.IGNORECASE)
_STADIUM_KEY_RE = re.compile(r"^StadiumName_(\d+)$", re.IGNORECASE)

# Esquema XML padrão de `LanguageStrings` (usado apenas se nenhum `*-meta.xml` existir em data/loc)
DEFAULT_LOC_META_XML = """<?xml version="1.0" encoding="utf-8"?>
<database>
  <table name="LanguageStrings">
    <field name="hashid" type="INTEGER" key="true" rangelow="0" rangehigh="4294967295" />
    <field name="stringid" type="STRING" />
    <field name="sourcetext" type="STRING" />
  </table>
</database>
"""


class LangServiceError(RuntimeError):
    """Erro controlado nas operações de arquivo de idioma."""

    def __init__(self, mensagem: str, status_code: int = 422) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_code = status_code


def ensure_lang_tables(conn: sqlite3.Connection) -> None:
    """Cria de forma preguiçosa a tabela `lang_overrides` sem alterar `schema.sql`."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS lang_overrides (
            lang_db_path   TEXT    NOT NULL,
            hashid         INTEGER NOT NULL,
            stringid       TEXT    NOT NULL DEFAULT '',
            original_text  TEXT    NOT NULL DEFAULT '',
            new_text       TEXT    NOT NULL,
            entity_type    TEXT    NOT NULL DEFAULT 'custom',
            entity_id      INTEGER,
            is_new         INTEGER NOT NULL DEFAULT 0 CHECK (is_new IN (0, 1)),
            updated_at     TEXT    NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (lang_db_path, hashid)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_lang_overrides_entity ON lang_overrides(entity_type, entity_id)"
    )


def _friendly_lang_label(filename: str) -> str:
    stem = Path(filename).stem.lower()
    if stem in _LANG_NAME_MAP:
        return f"{_LANG_NAME_MAP[stem]} ({filename})"
    return filename


def _find_project_game_roots(conn: sqlite3.Connection) -> list[Path]:
    """Localiza diretórios candidatos `data/loc` e `data/db` do projeto."""
    roots: list[Path] = []
    seen: set[Path] = set()
    try:
        meta = conn.execute(
            "SELECT fifa_install_path, source_db_path FROM project_meta WHERE id = 1"
        ).fetchone()
    except sqlite3.Error:
        return roots
    if meta is None:
        return roots

    def _add(p: Path) -> None:
        try:
            r = p.resolve()
        except OSError:
            return
        if r.is_dir() and r not in seen:
            seen.add(r)
            roots.append(r)

    src_db = str(meta["source_db_path"] or "").strip()
    if src_db:
        db_dir = Path(src_db).parent
        _add(db_dir.parent / "loc")
        _add(db_dir)

    install = str(meta["fifa_install_path"] or "").strip()
    if install:
        inst = Path(install)
        _add(inst / "Game" / "data" / "loc")
        _add(inst / "data" / "loc")
        _add(inst / "Game" / "data" / "db")
        _add(inst / "data" / "db")
        _add(inst / "loc")

    return roots


def find_lang_meta_xml(lang_db_path: Path) -> Path | None:
    """Encontra o `*-meta.xml` correspondente ao banco de idioma."""
    stem = lang_db_path.stem
    exact = lang_db_path.parent / f"{stem}-meta.xml"
    if exact.is_file():
        return exact
    # Alguns pacotes EA trazem `locale-meta.xml` ou um único `*-meta.xml` para todos os idiomas
    locale_xml = lang_db_path.parent / "locale-meta.xml"
    if locale_xml.is_file():
        return locale_xml
    try:
        for cand in sorted(lang_db_path.parent.glob("*-meta.xml")):
            if cand.is_file() and "fifa_ng_db" not in cand.name.lower():
                return cand
        for cand in sorted(lang_db_path.parent.glob("*.xml")):
            if cand.is_file():
                text = cand.read_text(encoding="utf-8", errors="ignore")
                if "LanguageStrings" in text:
                    return cand
    except OSError:
        return None
    return None


def discover_project_lang_dbs(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Lista arquivos de idioma (`.db`) encontrados na instalação do FIFA 14 do projeto."""
    ensure_lang_tables(conn)
    override_counts: dict[str, int] = {}
    for row in conn.execute(
        "SELECT lang_db_path, COUNT(*) AS qtd FROM lang_overrides GROUP BY lang_db_path"
    ).fetchall():
        override_counts[str(row["lang_db_path"]).lower()] = int(row["qtd"])

    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for folder in _find_project_game_roots(conn):
        try:
            items = sorted(folder.glob("*.db"))
        except OSError:
            continue
        for item in items:
            if not item.is_file():
                continue
            if item.name.lower() == "fifa_ng_db.db":
                continue
            resolved = str(item.resolve())
            key = resolved.lower()
            if key in seen:
                continue
            seen.add(key)
            meta = find_lang_meta_xml(item)
            try:
                size_bytes = int(item.stat().st_size)
            except OSError:
                size_bytes = 0
            found.append(
                {
                    "nome": item.name,
                    "codigo": item.stem.lower(),
                    "label": _friendly_lang_label(item.name),
                    "caminho": resolved,
                    "meta_xml": str(meta.resolve()) if meta else None,
                    "tamanho_bytes": size_bytes,
                    "pendentes": override_counts.get(key, 0),
                }
            )
    # Prioriza português do Brasil e inglês EUA na ordem
    priority = {"por_br": 0, "por_pt": 1, "eng_us": 2, "eng_gb": 3}
    found.sort(key=lambda x: (priority.get(x["codigo"], 99), x["nome"].lower()))
    return found


def resolve_allowed_lang_db(conn: sqlite3.Connection, lang_db_path: str) -> dict[str, Any]:
    """Garante que o arquivo solicitado pertence à lista detectada da instalação do projeto."""
    target = str(Path(lang_db_path).resolve()).lower()
    for item in discover_project_lang_dbs(conn):
        if item["caminho"].lower() == target:
            return item
    raise LangServiceError(
        "Arquivo de idioma não pertence à instalação do FIFA 14 deste projeto.",
        status_code=403,
    )


def _classify_stringid(stringid: str) -> tuple[str, int | None]:
    if not stringid:
        return "custom", None
    m = _CLUB_KEY_RE.match(stringid)
    if m:
        return "club", int(m.group(2))
    m = _LEAGUE_KEY_RE.match(stringid)
    if m:
        return "league", int(m.group(2))
    m = _STADIUM_KEY_RE.match(stringid)
    if m:
        return "stadium", int(m.group(1))
    return "custom", None


def _read_lang_rows(lang_db: Path, meta_xml: Path | None) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Lê a tabela `LanguageStrings` via `t3db_bridge` e identifica nomes das colunas."""
    tmp_meta: Path | None = None
    active_meta = meta_xml
    try:
        if active_meta is None:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".xml", encoding="utf-8", delete=False
            ) as tmp:
                tmp.write(DEFAULT_LOC_META_XML)
                tmp_meta = Path(tmp.name)
                active_meta = tmp_meta

        data = read_table(lang_db, active_meta, "LanguageStrings")
        rows = data.get("rows", []) if isinstance(data, dict) else []
        if not rows:
            return [], {"hash": "hashid", "stringid": "stringid", "text": "sourcetext"}

        sample_keys = {str(k).lower(): str(k) for k in rows[0].keys()}
        hash_col = sample_keys.get("hashid") or sample_keys.get("hash") or next(iter(rows[0].keys()))
        stringid_col = sample_keys.get("stringid") or sample_keys.get("key") or "stringid"
        text_col = (
            sample_keys.get("sourcetext")
            or sample_keys.get("text")
            or sample_keys.get("value")
            or "sourcetext"
        )
        return rows, {"hash": hash_col, "stringid": stringid_col, "text": text_col}
    except T3DBError as exc:
        raise LangServiceError(f"Falha ao ler tabela LanguageStrings em {lang_db.name}: {exc}") from exc
    finally:
        if tmp_meta is not None:
            tmp_meta.unlink(missing_ok=True)


def list_lang_strings(
    conn: sqlite3.Connection,
    lang_db_path: str,
    search: str = "",
    category: str = "todos",
    only_modified: bool = False,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    """Lista strings do arquivo de idioma com busca, filtro por entidade e sobreposições do projeto."""
    ensure_lang_tables(conn)
    meta = resolve_allowed_lang_db(conn, lang_db_path)
    resolved_path = meta["caminho"]
    meta_xml = Path(meta["meta_xml"]) if meta.get("meta_xml") else None

    overrides: dict[int, sqlite3.Row] = {}
    for row in conn.execute(
        "SELECT * FROM lang_overrides WHERE LOWER(lang_db_path) = LOWER(?)",
        (resolved_path,),
    ).fetchall():
        overrides[int(row["hashid"])] = row

    rows, cols = _read_lang_rows(Path(resolved_path), meta_xml)
    hash_col = cols["hash"]
    sid_col = cols["stringid"]
    txt_col = cols["text"]

    # Mapas de nomes atuais do projeto para facilitar comparação visual
    club_names: dict[int, str] = {}
    for r in conn.execute("SELECT teamid, teamname FROM teams").fetchall():
        club_names[int(r["teamid"])] = str(r["teamname"] or "")
    league_names: dict[int, str] = {}
    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='leagues'"
    ).fetchone():
        for r in conn.execute("SELECT leagueid, leaguename FROM leagues").fetchall():
            league_names[int(r["leagueid"])] = str(r["leaguename"] or "")

    term = search.strip().lower()
    items: list[dict[str, Any]] = []
    counts = {"todos": 0, "club": 0, "league": 0, "stadium": 0, "custom": 0, "modificados": 0}

    for raw in rows:
        try:
            hid = int(raw.get(hash_col))
        except (TypeError, ValueError):
            continue
        sid = str(raw.get(sid_col) or "")
        orig = str(raw.get(txt_col) or "")
        ov = overrides.get(hid)
        current_text = str(ov["new_text"]) if ov is not None else orig
        is_mod = ov is not None
        etype, eid = _classify_stringid(sid)

        counts["todos"] += 1
        counts[etype] = counts.get(etype, 0) + 1
        if is_mod:
            counts["modificados"] += 1

        if only_modified and not is_mod:
            continue
        if category != "todos" and category != "modificados" and etype != category:
            continue
        if category == "modificados" and not is_mod:
            continue

        project_name: str | None = None
        if etype == "club" and eid is not None:
            project_name = club_names.get(eid)
        elif etype == "league" and eid is not None:
            project_name = league_names.get(eid)

        if term:
            hay = f"{sid} {orig} {current_text} {hid} {project_name or ''}".lower()
            if term not in hay:
                continue

        items.append(
            {
                "hashid": hid,
                "stringid": sid,
                "original_text": orig,
                "current_text": current_text,
                "project_name": project_name,
                "entity_type": etype,
                "entity_id": eid,
                "modificado": is_mod,
            }
        )

    total = len(items)
    p = max(1, page)
    ps = max(10, min(200, page_size))
    start = (p - 1) * ps
    paged = items[start : start + ps]

    return {
        "arquivo": meta,
        "colunas": cols,
        "contadores": counts,
        "total_filtrado": total,
        "page": p,
        "page_size": ps,
        "itens": paged,
    }


def upsert_lang_override(
    conn: sqlite3.Connection,
    *,
    lang_db_path: str,
    hashid: int,
    new_text: str,
    stringid: str = "",
    original_text: str = "",
    validate_file: bool = True,
) -> dict[str, Any]:
    """Salva ou remove (se voltar ao texto original) uma alteração de string no projeto."""
    ensure_lang_tables(conn)
    if validate_file:
        meta = resolve_allowed_lang_db(conn, lang_db_path)
        resolved = meta["caminho"]
    else:
        resolved = str(Path(lang_db_path).resolve())

    cleaned = new_text.strip()
    if not cleaned:
        raise LangServiceError("O texto localizado não pode ficar vazio.")
    if len(cleaned) > 256:
        raise LangServiceError("O texto localizado deve ter no máximo 256 caracteres.")

    if cleaned == original_text and original_text != "":
        conn.execute(
            "DELETE FROM lang_overrides WHERE LOWER(lang_db_path) = LOWER(?) AND hashid = ?",
            (resolved, int(hashid)),
        )
        conn.commit()
        return {"removido": True, "hashid": int(hashid), "lang_db_path": resolved}

    etype, eid = _classify_stringid(stringid)
    conn.execute(
        """
        INSERT INTO lang_overrides
            (lang_db_path, hashid, stringid, original_text, new_text, entity_type, entity_id, is_new, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 0, datetime('now'))
        ON CONFLICT(lang_db_path, hashid) DO UPDATE SET
            stringid = CASE WHEN excluded.stringid != '' THEN excluded.stringid ELSE lang_overrides.stringid END,
            original_text = CASE WHEN excluded.original_text != '' THEN excluded.original_text ELSE lang_overrides.original_text END,
            new_text = excluded.new_text,
            entity_type = excluded.entity_type,
            entity_id = excluded.entity_id,
            updated_at = datetime('now')
        """,
        (resolved, int(hashid), stringid.strip(), original_text, cleaned, etype, eid),
    )
    conn.commit()
    return {
        "salvo": True,
        "hashid": int(hashid),
        "stringid": stringid.strip(),
        "new_text": cleaned,
        "entity_type": etype,
        "entity_id": eid,
        "lang_db_path": resolved,
    }


def delete_lang_override(
    conn: sqlite3.Connection,
    lang_db_path: str,
    hashid: int,
) -> dict[str, Any]:
    ensure_lang_tables(conn)
    cur = conn.execute(
        "DELETE FROM lang_overrides WHERE LOWER(lang_db_path) = LOWER(?) AND hashid = ?",
        (str(Path(lang_db_path).resolve()), int(hashid)),
    )
    conn.commit()
    return {"removido": cur.rowcount > 0, "hashid": int(hashid)}


def sync_project_names_to_lang(
    conn: sqlite3.Connection,
    lang_db_path: str,
    only_modified_entities: bool = True,
) -> dict[str, Any]:
    """Sincroniza nomes de clubes e ligas do projeto com as entradas existentes no arquivo de idioma."""
    ensure_lang_tables(conn)
    meta = resolve_allowed_lang_db(conn, lang_db_path)
    resolved = meta["caminho"]
    meta_xml = Path(meta["meta_xml"]) if meta.get("meta_xml") else None

    rows, cols = _read_lang_rows(Path(resolved), meta_xml)
    hash_col = cols["hash"]
    sid_col = cols["stringid"]
    txt_col = cols["text"]

    by_sid: dict[str, tuple[int, str, str]] = {}
    for raw in rows:
        sid = str(raw.get(sid_col) or "").strip()
        if not sid:
            continue
        try:
            hid = int(raw.get(hash_col))
        except (TypeError, ValueError):
            continue
        by_sid[sid.lower()] = (hid, sid, str(raw.get(txt_col) or ""))

    synced: list[dict[str, Any]] = []
    skipped_missing = 0

    def _sync_key(sid_candidate: str, desired: str, etype: str, eid: int) -> None:
        nonlocal skipped_missing
        val = desired.strip()
        if not val:
            return
        hit = by_sid.get(sid_candidate.lower())
        if hit is None:
            skipped_missing += 1
            return
        hid, real_sid, orig_text = hit
        if val == orig_text:
            return
        upsert_lang_override(
            conn,
            lang_db_path=resolved,
            hashid=hid,
            new_text=val,
            stringid=real_sid,
            original_text=orig_text,
            validate_file=False,
        )
        synced.append({"stringid": real_sid, "de": orig_text, "para": val, "entity_type": etype, "entity_id": eid})

    # Clubes
    team_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(teams)").fetchall()}
    has_team_mod = "is_modified" in team_cols
    has_team_cust = "is_custom" in team_cols
    if only_modified_entities and (has_team_mod or has_team_cust):
        conds = []
        if has_team_mod:
            conds.append("is_modified = 1")
        if has_team_cust:
            conds.append("is_custom = 1")
        team_rows = conn.execute(f"SELECT * FROM teams WHERE {' OR '.join(conds)}").fetchall()
    else:
        team_rows = conn.execute("SELECT * FROM teams").fetchall()

    for tr in team_rows:
        tid = int(tr["teamid"])
        tname = str(tr["teamname"] or "").strip()
        tabbr = str(tr["teamnameabbr"] or "").strip() if "teamnameabbr" in team_cols else ""
        if tname:
            _sync_key(f"TeamName_{tid}", tname, "club", tid)
            _sync_key(f"TeamName_Abbr15_{tid}", tname[:15], "club", tid)
            _sync_key(f"TeamName_Abbr10_{tid}", tname[:10], "club", tid)
            _sync_key(f"TeamName_Abbr7_{tid}", tname[:7], "club", tid)
        if tabbr:
            _sync_key(f"TeamName_Abbr3_{tid}", tabbr[:3].upper(), "club", tid)

    # Ligas
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='leagues'").fetchone():
        lg_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(leagues)").fetchall()}
        if only_modified_entities and ("is_modified" in lg_cols or "is_custom" in lg_cols):
            lg_rows = conn.execute(
                "SELECT * FROM leagues WHERE is_modified = 1 OR is_custom = 1"
            ).fetchall()
        else:
            lg_rows = conn.execute("SELECT * FROM leagues").fetchall()
        for lr in lg_rows:
            lid = int(lr["leagueid"])
            lname = str(lr["leaguename"] or "").strip()
            labbr = str(lr["leagueabbr"] or "").strip() if "leagueabbr" in lg_cols else ""
            if lname:
                _sync_key(f"LeagueName_{lid}", lname, "league", lid)
                _sync_key(f"LeagueName_Abbr15_{lid}", lname[:15], "league", lid)
            if labbr:
                _sync_key(f"LeagueName_Abbr3_{lid}", labbr[:3].upper(), "league", lid)

    if synced:
        conn.execute(
            """
            INSERT INTO audit_log (action, entity_type, message, details_json)
            VALUES ('sincronizacao_idioma', 'project', ?, ?)
            """,
            (
                f"{len(synced)} nome(s) sincronizado(s) com {meta['nome']}.",
                json.dumps({"arquivo": meta["nome"], "total": len(synced)}, ensure_ascii=False),
            ),
        )
        conn.commit()

    return {
        "arquivo": meta["nome"],
        "sincronizados": len(synced),
        "ignorados_sem_chave": skipped_missing,
        "itens": synced[:50],
    }


def collect_pending_lang_batches(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Agrupa `lang_overrides` pendentes por arquivo de idioma para prévia e patcher."""
    ensure_lang_tables(conn)
    rows = conn.execute(
        "SELECT * FROM lang_overrides ORDER BY lang_db_path, entity_type, entity_id, hashid"
    ).fetchall()
    if not rows:
        return []

    grouped: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        path_key = str(r["lang_db_path"])
        grouped.setdefault(path_key, []).append(
            {
                "hashid": int(r["hashid"]),
                "stringid": str(r["stringid"] or ""),
                "original_text": str(r["original_text"] or ""),
                "new_text": str(r["new_text"]),
                "entity_type": str(r["entity_type"] or "custom"),
                "entity_id": r["entity_id"],
            }
        )

    batches: list[dict[str, Any]] = []
    for raw_path, items in grouped.items():
        p = Path(raw_path)
        meta = find_lang_meta_xml(p) if p.is_file() else None
        batches.append(
            {
                "lang_db_path": str(p),
                "nome": p.name,
                "meta_xml": str(meta) if meta else None,
                "existe": p.is_file(),
                "total": len(items),
                "itens": items,
            }
        )
    return batches


def serialize_lang_batch(
    batch: dict[str, Any],
    out_path: Path,
) -> tuple[int, int]:
    """Aplica edições de um lote `LanguageStrings` via `t3db_bridge` em `out_path`."""
    lang_db = Path(batch["lang_db_path"])
    if not lang_db.is_file():
        raise LangServiceError(f"Arquivo de idioma não encontrado: {lang_db}")

    meta_xml = Path(batch["meta_xml"]) if batch.get("meta_xml") else find_lang_meta_xml(lang_db)
    tmp_meta: Path | None = None
    active_meta = meta_xml
    try:
        if active_meta is None:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".xml", encoding="utf-8", delete=False
            ) as tmp:
                tmp.write(DEFAULT_LOC_META_XML)
                tmp_meta = Path(tmp.name)
                active_meta = tmp_meta

        # Descobre os nomes exatos das colunas no arquivo real
        _, cols = _read_lang_rows(lang_db, active_meta)
        hash_col = cols["hash"]
        text_col = cols["text"]

        edits = [
            {
                "op": "update_row",
                "table": "LanguageStrings",
                "key": {hash_col: int(item["hashid"])},
                "values": {text_col: str(item["new_text"])},
            }
            for item in batch["itens"]
        ]
        bytes_written = apply_batch(lang_db, active_meta, edits, out_path)
        # Releitura de verificação antes da substituição atômica
        check = read_table(out_path, active_meta, "LanguageStrings")
        verified_rows = len(check.get("rows", [])) if isinstance(check, dict) else 0
        return bytes_written, verified_rows
    except T3DBError as exc:
        raise LangServiceError(f"Falha ao gravar {lang_db.name} via t3db: {exc}") from exc
    finally:
        if tmp_meta is not None:
            tmp_meta.unlink(missing_ok=True)


def clear_applied_lang_overrides(
    conn: sqlite3.Connection,
    lang_db_paths: list[str] | None = None,
) -> int:
    """Remove os overrides que já foram aplicados com sucesso no arquivo de idioma."""
    ensure_lang_tables(conn)
    if not lang_db_paths:
        cur = conn.execute("DELETE FROM lang_overrides")
        conn.commit()
        return cur.rowcount
    removed = 0
    for lp in lang_db_paths:
        cur = conn.execute(
            "DELETE FROM lang_overrides WHERE LOWER(lang_db_path) = LOWER(?)",
            (str(Path(lp).resolve()),),
        )
        removed += cur.rowcount
    conn.commit()
    return removed
