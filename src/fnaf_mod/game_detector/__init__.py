"""Detecção da instalação do FNAF Mod."""

from fnaf_mod.game_detector.detector import GameDetector, GameInstallation
from fnaf_mod.game_detector.fnaf import (
    HALLOWEEN_EXECUTABLE,
    KNOWN_EXECUTABLES,
    PRIMARY_EXECUTABLE,
    FnafGameDetector,
    candidate_roots,
)

__all__ = [
    "HALLOWEEN_EXECUTABLE",
    "KNOWN_EXECUTABLES",
    "PRIMARY_EXECUTABLE",
    "FnafGameDetector",
    "GameDetector",
    "GameInstallation",
    "candidate_roots",
]
