"""Testes do contrato de backup."""

from pathlib import Path

from fnaf_mod.backup import BackupManager, BackupResult


class FakeBackupManager(BackupManager):
    """Backup manager de teste."""

    def create(self, root: Path, destination: Path) -> BackupResult:
        return BackupResult(source=root, destination=destination)

    def restore(self, backup: Path, destination: Path) -> None:
        return None


def test_fake_backup_manager_creates_result(tmp_path: Path) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "backup"

    result = FakeBackupManager().create(source, destination)

    assert result.source == source
    assert result.destination == destination
    assert result.manifest is None
    assert result.file_count == 0
