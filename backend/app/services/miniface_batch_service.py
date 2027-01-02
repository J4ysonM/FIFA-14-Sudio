"""Importação segura em lote de minifaces (PNG/JPG/WEBP) via arquivo ZIP ou pasta.

Garante proteção contra path traversal (Zip Slip), links simbólicos, arquivos
falsificados (validação por assinatura binária) e pacotes gigantes (zip bomb).
Os arquivos importados são gravados em `{project_id}_assets/faces/player_{id}.{ext}`
e marcados em `players.raw_json.face_file` para que o Patcher converta e grave
automaticamente em `data/ui/imgassets/heads/2dheads/p{id}.dds`.
"""

from __future__ import annotations

import io
import json
import re
import sqlite3
import time
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from backend.app.services.fifa14_assets import PROJECTS_DIR, SAFE_PROJECT_ID

MAX_ZIP_BYTES = 100 * 1024 * 1024  # 100 MB
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB por imagem
MAX_BATCH_FILES = 5000
MAX_TOTAL_UNCOMPRESSED_BYTES = 250 * 1024 * 1024  # 250 MB total descompactado
MAX_PREVIEW_ITEMS = 300

ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}

# Padrões comuns de pacotes de minifaces do FIFA 14:
#   p158023.png, 158023.png, player_158023.jpg, 00158023_messi.webp, head-20801.png
_PREFIX_ID_RE = re.compile(
    r"^(?:p|player|face|head|miniface|mf)?[_\-\s]*0*(\d{1,9})(?:\D.*)?$",
    re.IGNORECASE,
)


class MinifaceBatchError(RuntimeError):
    """Erro de validação ou segurança na importação em lote."""

    def __init__(self, mensagem: str, status_code: int = 422) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_code = status_code


def detect_image_ext(data: bytes) -> str | None:
    """Identifica o formato real da imagem pelos bytes mágicos (ignora extensão)."""
    if len(data) >= 8 and data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if len(data) >= 3 and data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def safe_basename(raw_name: str) -> str:
    """Extrai apenas o nome do arquivo, bloqueando barras POSIX/Windows."""
    cleaned = str(raw_name or "").replace("\\", "/")
    name = PurePosixPath(cleaned).name
    if not name or name in (".", ".."):
        return ""
    # Sanitiza novamente via PureWindowsPath por garantia
    return PureWindowsPath(name).name.strip()


def extract_candidate_id(filename: str) -> int | None:
    """Extrai o ID numérico do jogador a partir do nome do arquivo de miniface."""
    base = safe_basename(filename)
    if not base:
        return None
    stem = Path(base).stem.strip()
    if not stem:
        return None
    if stem.isdigit():
        val = int(stem)
        return val if val > 0 else None
    match = _PREFIX_ID_RE.match(stem)
    if match:
        val = int(match.group(1))
        return val if val > 0 else None
    return None


def _is_ignored_archive_entry(raw_name: str) -> bool:
    normalized = str(raw_name or "").replace("\\", "/")
    parts = [p for p in normalized.split("/") if p]
    if not parts:
        return True
    if any(p == "__MACOSX" for p in parts):
        return True
    last = parts[-1]
    if last.startswith(".") or last.lower() in ("thumbs.db", "desktop.ini"):
        return True
    return False


def _is_zip_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0o170000
    return mode == 0o120000


def extract_entries_from_zip(zip_bytes: bytes) -> tuple[list[tuple[str, bytes]], list[dict[str, Any]]]:
    """Lê imagens de um arquivo ZIP em memória com limites anti zip-bomb e Zip Slip.

    Retorna `(imagens_validas, avisos_ignorados)` onde `imagens_validas` contém
    pares `(nome_seguro, bytes)`.
    """
    if not zip_bytes:
        raise MinifaceBatchError("O arquivo ZIP enviado está vazio.")
    if len(zip_bytes) > MAX_ZIP_BYTES:
        raise MinifaceBatchError("O arquivo ZIP excede o limite de 100 MB.")

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise MinifaceBatchError("Arquivo ZIP inválido ou corrompido.") from exc

    files: list[tuple[str, bytes]] = []
    skipped: list[dict[str, Any]] = []
    total_uncompressed = 0

    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_BATCH_FILES:
            raise MinifaceBatchError(
                f"O arquivo ZIP possui {len(infos)} itens (limite máximo: {MAX_BATCH_FILES})."
            )
        for info in infos:
            if info.is_dir():
                continue
            if _is_ignored_archive_entry(info.filename):
                continue
            base = safe_basename(info.filename)
            if not base:
                continue
            if _is_zip_symlink(info):
                skipped.append(
                    {
                        "arquivo": base,
                        "status": "invalido",
                        "detalhe": "Link simbólico rejeitado por segurança.",
                    }
                )
                continue
            if info.flag_bits & 0x1:
                skipped.append(
                    {
                        "arquivo": base,
                        "status": "invalido",
                        "detalhe": "Arquivo protegido por senha (não suportado).",
                    }
                )
                continue
            ext = Path(base).suffix.lower()
            if ext not in ALLOWED_EXTENSIONS:
                skipped.append(
                    {
                        "arquivo": base,
                        "status": "invalido",
                        "detalhe": f"Extensão não suportada ({ext or 'sem extensão'}).",
                    }
                )
                continue
            if info.file_size > MAX_IMAGE_BYTES:
                skipped.append(
                    {
                        "arquivo": base,
                        "status": "invalido",
                        "detalhe": "Imagem excede 5 MB descompactada.",
                    }
                )
                continue
            if total_uncompressed + info.file_size > MAX_TOTAL_UNCOMPRESSED_BYTES:
                raise MinifaceBatchError(
                    "O tamanho total descompactado excede o limite de segurança de 250 MB."
                )
            with zf.open(info, "r") as stream:
                data = stream.read(MAX_IMAGE_BYTES + 1)
            if len(data) > MAX_IMAGE_BYTES:
                skipped.append(
                    {
                        "arquivo": base,
                        "status": "invalido",
                        "detalhe": "Imagem excede 5 MB ao descompactar.",
                    }
                )
                continue
            total_uncompressed += len(data)
            if total_uncompressed > MAX_TOTAL_UNCOMPRESSED_BYTES:
                raise MinifaceBatchError(
                    "O tamanho total descompactado excede o limite de segurança de 250 MB."
                )
            files.append((base, data))

    return files, skipped


def _load_player_lookup(conn: sqlite3.Connection) -> tuple[dict[int, dict[str, Any]], dict[int, int]]:
    """Carrega mapa `playerid -> metadados` e mapa único `headassetid -> playerid`."""
    rows = conn.execute(
        """
        SELECT
            p.playerid,
            p.headassetid,
            p.raw_json,
            COALESCE(NULLIF(cn.name, ''), TRIM(COALESCE(fn.name, '') || ' ' || COALESCE(ln.name, ''))) AS display_name,
            (
                SELECT t.teamname
                FROM teamplayerlinks tpl
                JOIN teams t ON t.teamid = tpl.teamid
                WHERE tpl.playerid = p.playerid
                ORDER BY tpl.artificialkey ASC
                LIMIT 1
            ) AS club_name
        FROM players p
        LEFT JOIN playernames cn ON cn.nameid = p.commonnameid
        LEFT JOIN playernames fn ON fn.nameid = p.firstnameid
        LEFT JOIN playernames ln ON ln.nameid = p.lastnameid
        """
    ).fetchall()

    by_id: dict[int, dict[str, Any]] = {}
    head_counts: dict[int, list[int]] = {}
    for r in rows:
        pid = int(r["playerid"])
        hid = int(r["headassetid"] or 0)
        try:
            raw_obj = json.loads(r["raw_json"] or "{}")
            if not isinstance(raw_obj, dict):
                raw_obj = {}
        except (TypeError, json.JSONDecodeError):
            raw_obj = {}
        by_id[pid] = {
            "playerid": pid,
            "headassetid": hid,
            "nome": str(r["display_name"] or "").strip() or f"ID {pid}",
            "clube": str(r["club_name"] or "").strip(),
            "raw_obj": raw_obj,
        }
        if hid > 0:
            head_counts.setdefault(hid, []).append(pid)

    unique_head = {hid: pids[0] for hid, pids in head_counts.items() if len(pids) == 1}
    return by_id, unique_head


def _parse_json_safe(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    try:
        obj = json.loads(raw or "{}")
        return obj if isinstance(obj, dict) else {}
    except (TypeError, json.JSONDecodeError):
        return {}


def process_miniface_batch(
    conn: sqlite3.Connection,
    project_id: str,
    files: list[tuple[str, bytes]],
    *,
    overwrite: bool = True,
    dry_run: bool = False,
    match_headassetid: bool = True,
    pre_skipped: list[dict[str, Any]] | None = None,
    source_label: str = "lote",
    projects_dir: Path | None = None,
) -> dict[str, Any]:
    """Valida, combina e (quando `dry_run=False`) grava minifaces em lote."""
    if not SAFE_PROJECT_ID.match(project_id):
        raise MinifaceBatchError("Projeto inválido.")

    if len(files) > MAX_BATCH_FILES:
        raise MinifaceBatchError(f"Limite máximo excedido: até {MAX_BATCH_FILES} imagens por lote.")

    base_dir = (projects_dir or PROJECTS_DIR).resolve()
    assets_root = (base_dir / f"{project_id}_assets").resolve()
    faces_dir = (assets_root / "faces").resolve()
    if not faces_dir.is_relative_to(base_dir):
        raise MinifaceBatchError("Diretório de destino inválido.", status_code=403)

    by_id, unique_head = _load_player_lookup(conn)
    resumo = {
        "total_arquivos": len(files) + len(pre_skipped or []),
        "combinados": 0,
        "importados": 0,
        "substituidos": 0,
        "ignorados_existente": 0,
        "sem_correspondencia": 0,
        "invalidos": 0,
        "duplicados_no_lote": 0,
    }
    itens: list[dict[str, Any]] = []
    for sk in pre_skipped or []:
        resumo["invalidos"] += 1
        if len(itens) < MAX_PREVIEW_ITEMS:
            itens.append(
                {
                    "arquivo": safe_basename(sk.get("arquivo", "")),
                    "playerid": None,
                    "nome_jogador": "",
                    "clube": "",
                    "match_by": None,
                    "status": "invalido",
                    "detalhe": str(sk.get("detalhe") or "Arquivo ignorado."),
                    "tamanho_bytes": 0,
                }
            )

    if not dry_run:
        faces_dir.mkdir(parents=True, exist_ok=True)

    seen_pids: set[int] = set()
    stamp = int(time.time())
    db_updates: list[tuple[str, int]] = []

    for raw_name, data in files:
        fname = safe_basename(raw_name)
        size = len(data)
        if not fname:
            resumo["invalidos"] += 1
            continue

        if size == 0 or size > MAX_IMAGE_BYTES:
            resumo["invalidos"] += 1
            if len(itens) < MAX_PREVIEW_ITEMS:
                itens.append(
                    {
                        "arquivo": fname,
                        "playerid": None,
                        "nome_jogador": "",
                        "clube": "",
                        "match_by": None,
                        "status": "invalido",
                        "detalhe": "Imagem vazia ou acima de 5 MB.",
                        "tamanho_bytes": size,
                    }
                )
            continue

        ext = detect_image_ext(data)
        if ext is None:
            resumo["invalidos"] += 1
            if len(itens) < MAX_PREVIEW_ITEMS:
                itens.append(
                    {
                        "arquivo": fname,
                        "playerid": None,
                        "nome_jogador": "",
                        "clube": "",
                        "match_by": None,
                        "status": "invalido",
                        "detalhe": "Conteúdo inválido (use PNG, JPG ou WEBP real).",
                        "tamanho_bytes": size,
                    }
                )
            continue

        cand_id = extract_candidate_id(fname)
        if cand_id is None:
            resumo["sem_correspondencia"] += 1
            if len(itens) < MAX_PREVIEW_ITEMS:
                itens.append(
                    {
                        "arquivo": fname,
                        "playerid": None,
                        "nome_jogador": "",
                        "clube": "",
                        "match_by": None,
                        "status": "sem_correspondencia",
                        "detalhe": "Não foi possível identificar o ID no nome do arquivo (ex.: p158023.png).",
                        "tamanho_bytes": size,
                    }
                )
            continue

        match_by: str | None = None
        player_info = by_id.get(cand_id)
        if player_info is not None:
            match_by = "playerid"
        elif match_headassetid and cand_id in unique_head:
            player_info = by_id.get(unique_head[cand_id])
            if player_info is not None:
                match_by = "headassetid"

        if player_info is None:
            resumo["sem_correspondencia"] += 1
            if len(itens) < MAX_PREVIEW_ITEMS:
                itens.append(
                    {
                        "arquivo": fname,
                        "playerid": cand_id,
                        "nome_jogador": "",
                        "clube": "",
                        "match_by": None,
                        "status": "sem_correspondencia",
                        "detalhe": f"Nenhum jogador encontrado com ID {cand_id}.",
                        "tamanho_bytes": size,
                    }
                )
            continue

        pid = int(player_info["playerid"])
        if pid in seen_pids:
            resumo["duplicados_no_lote"] += 1
            if len(itens) < MAX_PREVIEW_ITEMS:
                itens.append(
                    {
                        "arquivo": fname,
                        "playerid": pid,
                        "nome_jogador": player_info["nome"],
                        "clube": player_info["clube"],
                        "match_by": match_by,
                        "status": "duplicado",
                        "detalhe": "Outro arquivo do mesmo lote já foi associado a este jogador.",
                        "tamanho_bytes": size,
                    }
                )
            continue
        seen_pids.add(pid)
        resumo["combinados"] += 1

        raw_obj = _parse_json_safe(player_info["raw_obj"])
        existing_file = raw_obj.get("face_file")
        has_existing = False
        if existing_file:
            existing_path = (faces_dir / safe_basename(str(existing_file))).resolve()
            if existing_path.is_relative_to(assets_root) and existing_path.is_file():
                has_existing = True

        if has_existing and not overwrite:
            resumo["ignorados_existente"] += 1
            if len(itens) < MAX_PREVIEW_ITEMS:
                itens.append(
                    {
                        "arquivo": fname,
                        "playerid": pid,
                        "nome_jogador": player_info["nome"],
                        "clube": player_info["clube"],
                        "match_by": match_by,
                        "status": "ignorado_existente",
                        "detalhe": "Jogador já possui miniface customizada.",
                        "tamanho_bytes": size,
                    }
                )
            continue

        if has_existing:
            resumo["substituidos"] += 1
            status = "substituido"
            detail = f"Substituirá miniface atual → player_{pid}{ext}"
        else:
            resumo["importados"] += 1
            status = "importado"
            detail = f"Nova miniface → player_{pid}{ext}"

        if match_by == "headassetid":
            detail += f" (via headassetid {cand_id})"

        if not dry_run:
            target = (faces_dir / f"player_{pid}{ext}").resolve()
            if not target.is_relative_to(faces_dir):
                raise MinifaceBatchError("Caminho de destino inválido.", status_code=403)
            for old_ext in (".png", ".jpg", ".webp"):
                old_target = (faces_dir / f"player_{pid}{old_ext}").resolve()
                if old_target.is_relative_to(faces_dir) and old_target != target:
                    old_target.unlink(missing_ok=True)
            target.write_bytes(data)

            raw_obj["face_file"] = f"player_{pid}{ext}"
            raw_obj["face_updated_at"] = stamp
            db_updates.append((json.dumps(raw_obj, ensure_ascii=False), pid))

        if len(itens) < MAX_PREVIEW_ITEMS:
            itens.append(
                {
                    "arquivo": fname,
                    "playerid": pid,
                    "nome_jogador": player_info["nome"],
                    "clube": player_info["clube"],
                    "match_by": match_by,
                    "status": status,
                    "detalhe": detail if dry_run else detail.replace("Substituirá", "Substituída"),
                    "tamanho_bytes": size,
                }
            )

    if not dry_run and db_updates:
        conn.executemany(
            "UPDATE players SET raw_json = ?, is_modified = 1 WHERE playerid = ?",
            db_updates,
        )
        total_applied = resumo["importados"] + resumo["substituidos"]
        conn.execute(
            """
            INSERT INTO audit_log (action, entity_type, entity_id, message, details_json)
            VALUES ('importacao_minifaces_lote', 'player', NULL, ?, ?)
            """,
            (
                f"Importação de minifaces em lote ({source_label}): {total_applied} aplicadas.",
                json.dumps(resumo, ensure_ascii=False),
            ),
        )
        conn.commit()

    return {
        "dry_run": dry_run,
        "resumo": resumo,
        "itens": itens,
        "itens_truncados": resumo["total_arquivos"] > MAX_PREVIEW_ITEMS,
    }
