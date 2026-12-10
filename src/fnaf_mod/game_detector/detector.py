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

    def __init__(self, root: Path) -> None:
        self._root = root

    @property
    def root(self) -> Path:
        """Diretório candidato a instalação."""
        return self._root

    @abstractmethod
    def detect(self) -> GameInstallation:
        """Detecta e retorna a instalação, ou levanta DetectionError."""
