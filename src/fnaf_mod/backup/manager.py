"""Gerenciamento de backups."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class BackupResult:
    """Resultado de uma operação de backup."""

    source: Path
    destination: Path


class BackupManager(ABC):
    """Contrato para criação e restauração de backups."""

    @abstractmethod
    def create(self, source: Path, destination: Path) -> BackupResult:
        """Cria um backup a partir da origem informada."""

    @abstractmethod
    def restore(self, backup: Path, destination: Path) -> None:
        """Restaura um backup no destino informado."""
