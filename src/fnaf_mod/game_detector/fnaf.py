"""Detector concreto para instalações de FNAF 4."""

from __future__ import annotations

from pathlib import Path

from fnaf_mod.errors import DetectionError
from fnaf_mod.game_detector.detector import GameDetector, GameInstallation

PRIMARY_EXECUTABLE = "FiveNightsatFreddys4.exe"
HALLOWEEN_EXECUTABLE = "HalloweenEdition.exe"
KNOWN_EXECUTABLES: tuple[str, ...] = (PRIMARY_EXECUTABLE, HALLOWEEN_EXECUTABLE)


class FnafGameDetector(GameDetector):
    """Valida um diretório como instalação de FNAF 4."""

    def detect(self) -> GameInstallation:
        """Valida a raiz e retorna a instalação encontrada."""
        root = self.root
        if not root.exists():
            raise DetectionError(f"diretório não encontrado: {root}")
        if not root.is_dir():
            raise DetectionError(f"o caminho não é um diretório: {root}")
        executables = self._find_executables(root)
        executable = executables.get(PRIMARY_EXECUTABLE) or executables.get(HALLOWEEN_EXECUTABLE)
        if executable is None:
            expected = ", ".join(KNOWN_EXECUTABLES)
            raise DetectionError(
                f"nenhum executável esperado em {root}; esperado um de: {expected}"
            )
        return GameInstallation(root=root.resolve(), executable=executable)

    @staticmethod
    def _find_executables(root: Path) -> dict[str, Path]:
        by_casefold = {name.casefold(): name for name in KNOWN_EXECUTABLES}
        found: dict[str, Path] = {}
        try:
            entries = sorted(root.iterdir(), key=lambda entry: entry.name.casefold())
        except PermissionError as exc:
            raise DetectionError(f"sem permissão para ler {root}") from exc
        except OSError as exc:
            raise DetectionError(f"falha ao ler {root}: {exc}") from exc
        for entry in entries:
            canonical = by_casefold.get(entry.name.casefold())
            if canonical is not None and entry.is_file():
                found.setdefault(canonical, entry)
        return found


def candidate_roots() -> tuple[Path, ...]:
    """Retorna instalações candidatas conhecidas (Windows e Linux/Proton)."""
    home = Path.home()
    candidates = (
        Path("C:/Program Files (x86)/Steam/steamapps/common/Five Nights at Freddy's 4"),
        Path("C:/Program Files/Steam/steamapps/common/Five Nights at Freddy's 4"),
        home / ".steam/steam/steamapps/common/Five Nights at Freddy's 4",
        home / ".local/share/Steam/steamapps/common/Five Nights at Freddy's 4",
    )
    return tuple(candidate for candidate in candidates if candidate.is_dir())
