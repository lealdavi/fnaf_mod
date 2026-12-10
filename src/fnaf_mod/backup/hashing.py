"""Backup em disco com hashes SHA-256 e manifesto."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path, PurePosixPath

from fnaf_mod.backup.manager import BackupManager, BackupResult
from fnaf_mod.backup.manifest import BackupManifest, ManifestEntry
from fnaf_mod.errors import BackupError, RestoreError, UnsafePathError
from fnaf_mod.fs import ensure_within, safe_relative_path, sha256_file
from fnaf_mod.paths import FILES_DIR_NAME, MANIFEST_NAME, STAGING_PREFIX


def _raise_walk_error(error: OSError) -> None:
    raise error


def _within(candidate: Path, parent: Path) -> bool:
    return candidate.resolve().is_relative_to(parent)


class HashingBackupManager(BackupManager):
    """Copia a instalação, calcula SHA-256 e grava um manifesto."""

    def create(self, root: Path, destination: Path) -> BackupResult:
        """Copia os arquivos da instalação e grava o manifesto."""
        root = root.resolve()
        destination = destination.resolve()
        self._validate_source(root)
        if destination == root:
            raise BackupError("o destino do backup não pode ser a própria instalação")
        if root.is_relative_to(destination):
            raise BackupError("o destino do backup não pode conter a instalação")
        self._prepare_destination(destination)
        relative_files = self._collect_files(root, destination)
        files_dir = destination / FILES_DIR_NAME
        entries: list[ManifestEntry] = []
        for relative in relative_files:
            source = root / relative
            target = files_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(source, target)
            except OSError as exc:
                raise BackupError(f"falha ao copiar {source}: {exc}") from exc
            entries.append(
                ManifestEntry(
                    path=relative.as_posix(),
                    size=target.stat().st_size,
                    sha256=sha256_file(target),
                )
            )
        manifest = BackupManifest.create(root, entries)
        manifest.save(destination / MANIFEST_NAME)
        return BackupResult(
            source=root,
            destination=destination,
            manifest=destination / MANIFEST_NAME,
            file_count=len(entries),
        )

    def restore(self, backup: Path, destination: Path) -> None:
        """Restaura o backup de forma transacional.

        Primeiro valida todos os hashes; só então copia para um diretório de
        preparação e substitui cada destino atomicamente. Assim, um backup
        corrompido não altera nenhum arquivo da instalação.
        """
        backup = backup.resolve()
        destination = destination.resolve()
        manifest = BackupManifest.load(backup / MANIFEST_NAME)
        files_dir = backup / FILES_DIR_NAME
        if not files_dir.is_dir():
            raise RestoreError(f"diretório de arquivos do backup ausente: {files_dir}")
        planned = self._preflight(files_dir, destination, manifest)
        try:
            destination.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise RestoreError(f"não foi possível criar {destination}: {exc}") from exc
        staging = Path(tempfile.mkdtemp(dir=destination, prefix=STAGING_PREFIX))
        try:
            staged: list[tuple[Path, Path]] = []
            for relative, target in planned:
                staged_path = staging / relative
                staged_path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copy2(files_dir / relative, staged_path)
                except OSError as exc:
                    raise RestoreError(f"falha ao preparar {relative.as_posix()}: {exc}") from exc
                staged.append((staged_path, target))
            for staged_path, target in staged:
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    staged_path.replace(target)
                except OSError as exc:
                    raise RestoreError(f"falha ao restaurar {target}: {exc}") from exc
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    @staticmethod
    def _preflight(
        files_dir: Path,
        destination: Path,
        manifest: BackupManifest,
    ) -> list[tuple[PurePosixPath, Path]]:
        planned: list[tuple[PurePosixPath, Path]] = []
        for entry in manifest.entries:
            relative = safe_relative_path(entry.path)
            source = files_dir / relative
            if not source.is_file():
                raise RestoreError(f"arquivo do backup ausente: {source}")
            try:
                source_hash = sha256_file(source)
            except OSError as exc:
                raise RestoreError(f"não foi possível ler {source}: {exc}") from exc
            if source_hash != entry.sha256:
                raise RestoreError(f"backup corrompido: {relative.as_posix()}")
            planned.append((relative, ensure_within(destination, destination / relative)))
        return planned

    @staticmethod
    def _validate_source(root: Path) -> None:
        if not root.exists():
            raise BackupError(f"diretório não encontrado: {root}")
        if not root.is_dir():
            raise BackupError(f"o caminho não é um diretório: {root}")

    @staticmethod
    def _prepare_destination(destination: Path) -> None:
        if destination.exists():
            if not destination.is_dir():
                raise BackupError(f"o destino do backup não é um diretório: {destination}")
            return
        try:
            destination.mkdir(parents=True)
        except OSError as exc:
            raise BackupError(f"não foi possível criar {destination}: {exc}") from exc

    @staticmethod
    def _collect_files(root: Path, destination: Path) -> tuple[Path, ...]:
        relative_files: list[Path] = []
        try:
            for dirpath, dirnames, filenames in os.walk(root, onerror=_raise_walk_error):
                base = Path(dirpath)
                kept: list[str] = []
                for name in dirnames:
                    candidate = base / name
                    if candidate.is_symlink():
                        raise UnsafePathError(f"diretório simbólico não suportado: {candidate}")
                    if _within(candidate, destination):
                        continue
                    kept.append(name)
                dirnames[:] = kept
                for filename in filenames:
                    path = base / filename
                    if path.is_symlink() and not path.resolve().is_relative_to(root):
                        raise UnsafePathError(f"link simbólico aponta para fora da raiz: {path}")
                    if _within(path, destination):
                        continue
                    relative_files.append(path.relative_to(root))
        except OSError as exc:
            raise BackupError(f"falha ao listar {root}: {exc}") from exc
        relative_files.sort(key=lambda item: item.as_posix())
        return tuple(relative_files)
