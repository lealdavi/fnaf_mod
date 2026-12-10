"""Testes do motor de aplicação com rollback."""

import hashlib
from pathlib import Path

import pytest

from fnaf_mod.apply import Transformation, TransformStep, apply_transformation
from fnaf_mod.backup import BackupManager, BackupManifest, BackupResult, HashingBackupManager
from fnaf_mod.errors import BackupError, RollbackError, UnsafePathError
from fnaf_mod.game_detector import GameInstallation
from fnaf_mod.paths import EXPECTED_MANIFEST_NAME


class FakeTransformation(Transformation):
    """Transformação de teste com passos fixos."""

    name = "fake"

    def __init__(self, steps: tuple[TransformStep, ...]) -> None:
        self._steps = steps

    def plan(self, installation: GameInstallation) -> tuple[TransformStep, ...]:
        return self._steps


class FailingRestoreManager(BackupManager):
    """Backup manager cujo restore sempre falha."""

    def create(self, root: Path, destination: Path) -> BackupResult:
        destination.mkdir(parents=True, exist_ok=True)
        manifest = destination / "manifest.json"
        BackupManifest.create(root, []).save(manifest)
        return BackupResult(
            source=root,
            destination=destination,
            manifest=manifest,
        )

    def restore(self, backup: Path, destination: Path) -> None:
        raise BackupError("restore indisponível")


def test_apply_writes_files_and_expected_manifest(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    (root / "game.exe").write_bytes(b"original")
    backup_dir = tmp_path / "backup"
    installation = GameInstallation(root=root)
    transformation = FakeTransformation(
        (TransformStep("game.exe", b"mod"), TransformStep("novo.txt", b"novo"))
    )

    result = apply_transformation(
        installation,
        transformation.plan(installation),
        HashingBackupManager(),
        backup_dir,
    )

    assert result.file_count == 1
    assert (root / "game.exe").read_bytes() == b"mod"
    assert (root / "novo.txt").read_bytes() == b"novo"
    expected = BackupManifest.load(backup_dir / EXPECTED_MANIFEST_NAME)
    by_path = {entry.path: entry for entry in expected.entries}
    assert by_path["game.exe"].sha256 == hashlib.sha256(b"mod").hexdigest()
    assert by_path["game.exe"].size == 3
    assert by_path["novo.txt"].sha256 == hashlib.sha256(b"novo").hexdigest()


def test_failed_apply_rolls_back_written_files(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    (root / "game.exe").write_bytes(b"original")
    backup_dir = tmp_path / "backup"
    installation = GameInstallation(root=root)
    transformation = FakeTransformation(
        (
            TransformStep("game.exe", b"mod"),
            TransformStep("novo.txt", b"novo"),
            TransformStep("../escape.txt", b"x"),
        )
    )

    with pytest.raises(UnsafePathError):
        apply_transformation(
            installation,
            transformation.plan(installation),
            HashingBackupManager(),
            backup_dir,
        )

    assert (root / "game.exe").read_bytes() == b"original"
    assert not (root / "novo.txt").exists()
    assert not (tmp_path / "escape.txt").exists()
    assert not (backup_dir / EXPECTED_MANIFEST_NAME).exists()


def test_rollback_failure_is_surfaced(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    installation = GameInstallation(root=root)
    transformation = FakeTransformation((TransformStep("../escape.txt", b"x"),))

    with pytest.raises(RollbackError, match="reverter"):
        apply_transformation(
            installation,
            transformation.plan(installation),
            FailingRestoreManager(),
            tmp_path / "backup",
        )
