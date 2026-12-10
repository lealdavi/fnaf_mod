"""Gerenciamento de backups."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class BackupResult:
    """Resultado de uma operação de backup."""

    source: Path
    destination: Path
    manifest: Path | None = None
    file_count: int = 0


class BackupManager(ABC):
    """Contrato para criação e restauração de backups."""

    @abstractmethod
    def create(self, root: Path, destination: Path) -> BackupResult:
        """Cria um backup da instalação em ``root`` no diretório ``destination``."""

    @abstractmethod
    def restore(self, backup: Path, destination: Path) -> None:
        """Restaura um backup no destino informado."""
