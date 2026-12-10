"""Testes do contrato de detecção."""

from pathlib import Path

from fnaf_mod.game_detector import GameDetector, GameInstallation


class FakeGameDetector(GameDetector):
    """Detector de teste."""

    def detect(self) -> GameInstallation:
        return GameInstallation(root=self.root)


def test_fake_detector_returns_installation(tmp_path: Path) -> None:
    installation = FakeGameDetector(tmp_path).detect()

    assert installation.root == tmp_path
    assert installation.executable is None
