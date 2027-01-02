"""Protocolo anti-crash para Modo Carreira do FIFA 14 (PC).

Inclui:
  - Backup completo com verificação SHA-256 antes de qualquer gravação.
  - Arquivamento seguro e limpeza de arquivos de elenco (`Squads*`) em Documentos/FIFA 14.
  - Substituição atômica de arquivo para nunca corromper `fifa_ng_db.db` pela metade.
  - Rollback em um clique com validação de integridade do manifesto.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")
SQUAD_FILE_PREFIXES = ("squads", "temp")


class SafetyError(RuntimeError):
    """Erro durante backup, verificação de hash, limpeza de squads ou rollback."""


def sha256_file(path: str | Path) -> str:
    """Calcula SHA-256 em streaming sem carregar o arquivo inteiro na RAM."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def detect_documents_fifa_dir() -> Path | None:
    """Localiza a pasta `Documentos/FIFA 14` (incluindo OneDrive no Windows)."""
    home = Path.home()
    candidates = [
        home / "Documents" / "FIFA 14",
        home / "Documentos" / "FIFA 14",
        home / "OneDrive" / "Documents" / "FIFA 14",
        home / "OneDrive" / "Documentos" / "FIFA 14",
    ]
    for c in candidates:
        if c.is_dir():
            return c
    return None


def list_squad_files(docs_dir: Path | None) -> list[dict[str, Any]]:
    """Lista arquivos de elenco em cache (`Squads*`) que podem causar crash após patch.

    NÃO inclui saves de Modo Carreira (`Career*`), garantindo segurança dos saves.
    """
    if docs_dir is None or not docs_dir.is_dir():
        return []
    found: list[dict[str, Any]] = []
    for entry in sorted(docs_dir.iterdir()):
        if not entry.is_file():
            continue
        lower = entry.name.lower()
        if lower.startswith(SQUAD_FILE_PREFIXES) and "career" not in lower:
            stat = entry.stat()
            found.append(
                {
                    "nome": entry.name,
                    "caminho": str(entry),
                    "tamanho_bytes": stat.st_size,
                }
            )
    return found


def find_bh_files(fifa_install_dir: Path) -> list[str]:
    """Localiza arquivos `.bh` próximos ao `fifa_ng_db.db` para diagnóstico."""
    results: list[str] = []
    for candidate in (fifa_install_dir, fifa_install_dir.parent, fifa_install_dir.parent.parent):
        if not candidate.is_dir():
            continue
        for bh in sorted(candidate.glob("*.bh")):
            results.append(str(bh))
        if results:
            break
    return results


def create_backup(
    source_db: Path,
    backup_root: Path,
    project_id: str,
    label: str = "Backup automático pré-patch",
    meta_xml: Path | None = None,
) -> dict[str, Any]:
    """Cria backup verificado por SHA-256 do `fifa_ng_db.db` original."""
    if not SAFE_ID_RE.match(project_id):
        raise SafetyError("Identificador de projeto inválido para backup.")
    if not source_db.is_file():
        raise SafetyError(f"Arquivo original não encontrado para backup: {source_db}")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    project_backups = (backup_root / project_id).resolve()
    backup_dir = (project_backups / timestamp).resolve()
    suffix = 2
    while backup_dir.exists():
        backup_dir = (project_backups / f"{timestamp}_{suffix}").resolve()
        suffix += 1
    backup_dir.mkdir(parents=True, exist_ok=True)

    source_hash = sha256_file(source_db)
    backup_db = backup_dir / source_db.name
    shutil.copy2(source_db, backup_db)

    copied_hash = sha256_file(backup_db)
    if copied_hash != source_hash:
        shutil.rmtree(backup_dir, ignore_errors=True)
        raise SafetyError("Falha na verificação SHA-256 do backup criado.")

    meta_name: str | None = None
    if meta_xml is not None and meta_xml.is_file():
        meta_name = meta_xml.name
        shutil.copy2(meta_xml, backup_dir / meta_name)

    manifest = {
        "backup_id": backup_dir.name,
        "project_id": project_id,
        "label": label,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "source_db_path": str(source_db.resolve()),
        "db_filename": source_db.name,
        "meta_filename": meta_name,
        "source_sha256": source_hash,
        "file_size": backup_db.stat().st_size,
        "archived_squad_files": [],
    }
    (backup_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {**manifest, "backup_dir": str(backup_dir)}


def archive_and_clear_squad_files(docs_dir: Path | None, backup_dir: Path) -> list[str]:
    """Move arquivos `Squads*` para dentro do backup e limpa `Documentos/FIFA 14`."""
    squads = list_squad_files(docs_dir)
    if not squads:
        return []

    squads_backup_dir = backup_dir / "squads_backup"
    squads_backup_dir.mkdir(parents=True, exist_ok=True)
    moved: list[dict[str, str]] = []

    for item in squads:
        src = Path(item["caminho"])
        dst = squads_backup_dir / src.name
        shutil.copy2(src, dst)
        src.unlink()
        moved.append({"nome": src.name, "origem": str(src)})

    manifest_path = backup_dir / "manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["archived_squad_files"] = moved
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return [m["nome"] for m in moved]


def atomic_replace_file(staged_file: Path, target_file: Path) -> None:
    """Substitui `target_file` atomicamente para evitar arquivo corrompido."""
    if not staged_file.is_file():
        raise SafetyError(f"Arquivo temporário gerado não encontrado: {staged_file}")
    tmp_target = target_file.parent / f".{target_file.name}.fifa14studio.tmp"
    try:
        shutil.copy2(staged_file, tmp_target)
        os.replace(tmp_target, target_file)
    except OSError as exc:
        if tmp_target.exists():
            tmp_target.unlink(missing_ok=True)
        raise SafetyError(
            f"Não foi possível substituir '{target_file}'. Feche o FIFA 14 antes de aplicar o patch. ({exc})"
        ) from exc


def apply_gfx_with_backup(
    game_dir: Path,
    rendered_files: list[tuple[str, bytes]],
    bh_patches: list[tuple[Path, bytes]],
    backup_dir: Path,
) -> dict[str, Any]:
    """Grava `.dds`/`.rx3` soltos e `.bh` atualizados com backup completo para rollback."""
    game_root = game_dir.resolve()
    gfx_backup_dir = (backup_dir / "gfx_backup").resolve()
    bh_backup_dir = gfx_backup_dir / "bh"
    loose_backup_dir = gfx_backup_dir / "loose"

    bh_manifest: list[dict[str, str]] = []
    loose_overwritten: list[dict[str, str]] = []
    loose_created: list[str] = []

    for bh_path, new_bh_bytes in bh_patches:
        bh_resolved = bh_path.resolve()
        try:
            rel_bh = bh_resolved.relative_to(game_root).as_posix()
        except ValueError:
            rel_bh = bh_resolved.name
        bak_bh = (bh_backup_dir / rel_bh).resolve()
        bak_bh.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(bh_resolved, bak_bh)
        bh_manifest.append({"original": str(bh_resolved), "backup": str(bak_bh)})

        tmp_bh = bh_resolved.parent / f".{bh_resolved.name}.fifa14studio.tmp"
        try:
            tmp_bh.write_bytes(new_bh_bytes)
            os.replace(tmp_bh, bh_resolved)
        except OSError as exc:
            tmp_bh.unlink(missing_ok=True)
            raise SafetyError(
                f"Não foi possível atualizar '{bh_resolved.name}'. Feche o FIFA 14 antes de aplicar. ({exc})"
            ) from exc

    for vpath, content in rendered_files:
        norm_rel = vpath.strip().lstrip("/\\").replace("\\", "/")
        target = (game_root / norm_rel).resolve()
        if not target.is_relative_to(game_root):
            raise SafetyError(f"Caminho gráfico inválido fora da pasta do jogo: {vpath}")
        if target.is_file():
            bak_file = (loose_backup_dir / norm_rel).resolve()
            bak_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, bak_file)
            loose_overwritten.append({"original": str(target), "backup": str(bak_file)})
        else:
            loose_created.append(str(target))

        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_gfx = target.parent / f".{target.name}.fifa14studio.tmp"
        try:
            tmp_gfx.write_bytes(content)
            os.replace(tmp_gfx, target)
        except OSError as exc:
            tmp_gfx.unlink(missing_ok=True)
            raise SafetyError(
                f"Não foi possível gravar gráfico '{target.name}'. Feche o FIFA 14 antes de aplicar. ({exc})"
            ) from exc

    manifest_path = backup_dir / "manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["gfx_backup"] = {
            "bh_files": bh_manifest,
            "loose_overwritten": loose_overwritten,
            "loose_created": loose_created,
        }
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    return {
        "files_written": len(rendered_files),
        "bh_updated": len(bh_manifest),
    }


def apply_lang_with_backup(
    staged_lang_files: list[tuple[Path, Path]],
    backup_dir: Path,
) -> dict[str, Any]:
    """Faz backup de cada arquivo de idioma (`por_br.db`, `eng_us.db`) e aplica substituição atômica."""
    lang_backup_dir = (backup_dir / "lang_backup").resolve()
    lang_manifest: list[dict[str, str]] = []

    for staged_file, target_lang_db in staged_lang_files:
        orig_resolved = target_lang_db.resolve()
        if not orig_resolved.is_file():
            raise SafetyError(f"Arquivo de idioma não encontrado: {orig_resolved}")
        lang_backup_dir.mkdir(parents=True, exist_ok=True)
        bak_file = (lang_backup_dir / orig_resolved.name).resolve()
        shutil.copy2(orig_resolved, bak_file)
        bak_hash = sha256_file(bak_file)
        atomic_replace_file(staged_file, orig_resolved)
        lang_manifest.append(
            {
                "original": str(orig_resolved),
                "backup": str(bak_file),
                "sha256": bak_hash,
            }
        )

    manifest_path = backup_dir / "manifest.json"
    if manifest_path.is_file() and lang_manifest:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["lang_backup"] = lang_manifest
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    return {"lang_updated": len(lang_manifest)}


def list_backups(backup_root: Path, project_id: str) -> list[dict[str, Any]]:
    """Lista backups disponíveis para o projeto (do mais recente para o mais antigo)."""
    if not SAFE_ID_RE.match(project_id):
        raise SafetyError("Identificador de projeto inválido.")
    project_backups = (backup_root / project_id).resolve()
    if not project_backups.is_dir():
        return []

    items: list[dict[str, Any]] = []
    for entry in sorted(project_backups.iterdir(), reverse=True):
        if not entry.is_dir():
            continue
        manifest_path = entry / "manifest.json"
        if not manifest_path.is_file():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            db_file = entry / manifest.get("db_filename", "fifa_ng_db.db")
            manifest["disponivel"] = db_file.is_file()
            manifest["backup_dir"] = str(entry)
            items.append(manifest)
        except (json.JSONDecodeError, OSError):
            continue
    return items


def restore_backup(backup_root: Path, project_id: str, backup_id: str) -> dict[str, Any]:
    """Restaura um backup validando integridade SHA-256 e restaurando squads e idioma arquivados."""
    if not SAFE_ID_RE.match(project_id) or not SAFE_ID_RE.match(backup_id):
        raise SafetyError("Identificador de backup ou projeto inválido.")

    project_backups = (backup_root / project_id).resolve()
    backup_dir = (project_backups / backup_id).resolve()
    if not backup_dir.is_relative_to(project_backups) or not backup_dir.is_dir():
        raise SafetyError(f"Backup '{backup_id}' não encontrado.")

    manifest_path = backup_dir / "manifest.json"
    if not manifest_path.is_file():
        raise SafetyError("Manifesto de backup ausente ou corrompido.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    db_file = backup_dir / manifest["db_filename"]
    if not db_file.is_file():
        raise SafetyError("Arquivo de banco dentro do backup está ausente.")

    expected_hash = manifest.get("source_sha256")
    actual_hash = sha256_file(db_file)
    if expected_hash and actual_hash != expected_hash:
        raise SafetyError("Integridade do backup falhou (SHA-256 divergente). Restauração abortada.")

    target_db = Path(manifest["source_db_path"])
    if not target_db.parent.is_dir():
        raise SafetyError(f"Pasta de destino não existe mais: {target_db.parent}")

    atomic_replace_file(db_file, target_db)

    restored_squads: list[str] = []
    squads_backup_dir = backup_dir / "squads_backup"
    for item in manifest.get("archived_squad_files", []):
        src = squads_backup_dir / item["nome"]
        dst = Path(item["origem"])
        if src.is_file() and dst.parent.is_dir():
            shutil.copy2(src, dst)
            restored_squads.append(item["nome"])

    restored_gfx = 0
    gfx_bak = manifest.get("gfx_backup")
    if isinstance(gfx_bak, dict):
        for entry in gfx_bak.get("bh_files", []):
            bak = Path(entry["backup"])
            orig = Path(entry["original"])
            if bak.is_file() and orig.parent.is_dir():
                atomic_replace_file(bak, orig)
                restored_gfx += 1
        for entry in gfx_bak.get("loose_overwritten", []):
            bak = Path(entry["backup"])
            orig = Path(entry["original"])
            if bak.is_file():
                orig.parent.mkdir(parents=True, exist_ok=True)
                atomic_replace_file(bak, orig)
                restored_gfx += 1
        for created_path in gfx_bak.get("loose_created", []):
            target = Path(created_path)
            if target.is_file():
                target.unlink(missing_ok=True)
                restored_gfx += 1

    restored_lang = 0
    for entry in manifest.get("lang_backup", []):
        bak = Path(entry["backup"])
        orig = Path(entry["original"])
        if bak.is_file() and orig.parent.is_dir():
            expected_lang_hash = entry.get("sha256")
            if expected_lang_hash and sha256_file(bak) != expected_lang_hash:
                continue
            atomic_replace_file(bak, orig)
            restored_lang += 1

    return {
        "restaurado": True,
        "backup_id": backup_id,
        "destino": str(target_db),
        "sha256": actual_hash,
        "squads_restaurados": restored_squads,
        "graficos_restaurados": restored_gfx,
        "idiomas_restaurados": restored_lang,
    }
