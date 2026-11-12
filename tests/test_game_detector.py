"""Testes do contrato de detecção."""

from pathlib import Path

from fnaf_mod.game_detector import GameDetector, GameInstallation


class FakeGameDetector(GameDetector):
    """Detector de teste."""

    def detect(self) -> GameInstallation | None:
        return GameInstallation(root=Path("/tmp/fnaf-mod"))


def test_fake_detector_returns_installation() -> None:
    installation = FakeGameDetector().detect()

    assert installation is not None
    assert installation.root == Path("/tmp/fnaf-mod")
    assert installation.executable is None
