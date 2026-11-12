"""Verificação de integridade dos arquivos."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class IntegrityIssue:
    """Arquivo ausente ou divergente em relação ao esperado."""

    path: Path
    expected: str | None = None
    actual: str | None = None


class IntegrityManager(ABC):
    """Contrato para verificação de integridade."""

    @abstractmethod
    def verify(self, root: Path) -> tuple[IntegrityIssue, ...]:
        """Verifica a integridade dos arquivos e retorna as divergências."""
