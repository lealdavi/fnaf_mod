"""Contrato e execução de transformações."""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from fnaf_mod.backup.manager import BackupManager, BackupResult
from fnaf_mod.backup.manifest import BackupManifest, ManifestEntry
from fnaf_mod.errors import (
    FnafModError,
    IntegrityError,
    RollbackError,
    TransformationError,
)
from fnaf_mod.fs import (
    atomic_write_bytes,
    ensure_within,
    safe_relative_path,
    sha256_file,
)
from fnaf_mod.game_detector.detector import GameInstallation
from fnaf_mod.paths import EXPECTED_MANIFEST_NAME, MANIFEST_NAME


@dataclass(frozen=True, slots=True)
class TransformStep:
    """Uma escrita planejada, relativa à raiz da instalação."""

    path: str
    payload: bytes


class Transformation(ABC):
    """Contrato para o motor de transformações da instalação."""

    name: str = "transformation"

    @abstractmethod
    def plan(self, installation: GameInstallation) -> tuple[TransformStep, ...]:
        """Retorna as escritas necessárias para aplicar a transformação."""


_REGISTRY: dict[str, Transformation] = {}


def register_transformation(transformation: Transformation) -> None:
    """Registra uma transformação disponível para a CLI."""
    _REGISTRY[transformation.name] = transformation


def registered_transformations() -> tuple[str, ...]:
    """Lista os nomes das transformações registradas."""
    return tuple(sorted(_REGISTRY))


def get_transformation(name: str) -> Transformation:
    """Busca uma transformação registrada pelo nome."""
    try:
        return _REGISTRY[name]
    except KeyError:
        available = ", ".join(registered_transformations()) or "nenhuma"
        raise TransformationError(
            f"transformação não registrada: {name!r} (disponíveis: {available})"
        ) from None


def apply_transformation(
    installation: GameInstallation,
    steps: Iterable[TransformStep],
    backup_manager: BackupManager,
    backup_dir: Path,
) -> BackupResult:
    """Cria backup, aplica as escritas e grava o manifesto esperado.

    Se qualquer escrita falhar, a instalação é restaurada a partir do backup.
    """
    root = installation.root
    backup = backup_manager.create(root, backup_dir)
    manifest_path = backup.manifest or (backup.destination / MANIFEST_NAME)
    original = BackupManifest.load(manifest_path)
    original_paths = {entry.path for entry in original.entries}
    expected_entries = {entry.path: entry for entry in original.entries}
    expected_path = backup.destination / EXPECTED_MANIFEST_NAME
    written: list[tuple[Path, str]] = []
    try:
        for step in steps:
            relative = safe_relative_path(step.path)
            relative_path = relative.as_posix()
            target = ensure_within(root, root / relative)
            atomic_write_bytes(target, step.payload)
            digest = hashlib.sha256(step.payload).hexdigest()
            if sha256_file(target) != digest:
                raise IntegrityError(f"escrita divergente em {relative_path}")
            written.append((target, relative_path))
            expected_entries[relative_path] = ManifestEntry(
                path=relative_path,
                size=len(step.payload),
                sha256=digest,
            )
        expected = BackupManifest.create(root, expected_entries.values())
        expected.save(expected_path)
    except Exception:
        expected_path.unlink(missing_ok=True)
        try:
            backup_manager.restore(backup.destination, root)
            for target, relative_path in written:
                if relative_path not in original_paths:
                    target.unlink(missing_ok=True)
        except FnafModError as rollback_error:
            raise RollbackError(
                f"falha ao reverter a instalação: {rollback_error}"
            ) from rollback_error
        raise
    return backup
