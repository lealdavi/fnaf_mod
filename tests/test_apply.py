"""Testes do contrato de transformação."""

from pathlib import Path

from fnaf_mod.apply import Transformation, TransformStep
from fnaf_mod.game_detector import GameInstallation


class FakeTransformation(Transformation):
    """Transformação de teste."""

    name = "fake"

    def plan(self, installation: GameInstallation) -> tuple[TransformStep, ...]:
        return (TransformStep(path="game.exe", payload=b"mod"),)


def test_fake_transformation_plans_steps(tmp_path: Path) -> None:
    installation = GameInstallation(root=tmp_path)

    steps = FakeTransformation().plan(installation)

    assert len(steps) == 1
    assert steps[0].path == "game.exe"
    assert steps[0].payload == b"mod"
