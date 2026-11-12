"""Detecção da instalação do FNAF Mod."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class GameInstallation:
    """Informações de uma instalação detectada."""

    root: Path
    executable: Path | None = None


class GameDetector(ABC):
    """Contrato para detecção da instalação do jogo."""

    @abstractmethod
    def detect(self) -> GameInstallation | None:
        """Detecta e retorna a instalação, se encontrada."""
