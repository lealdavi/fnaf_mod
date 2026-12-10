"""Verificação de integridade dos arquivos."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class IntegrityIssue:
    """Arquivo ausente, divergente ou não previsto."""

    path: Path
    expected: str | None = None
    actual: str | None = None
    kind: str = "modified"


class IntegrityManager(ABC):
    """Contrato para verificação de integridade."""

    @abstractmethod
    def verify(self, root: Path, manifest: Path) -> tuple[IntegrityIssue, ...]:
        """Compara ``root`` com o manifesto e retorna as divergências."""
