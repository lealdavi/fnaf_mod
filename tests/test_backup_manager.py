"""Testes do contrato de backup."""

from pathlib import Path

from fnaf_mod.backup import BackupManager, BackupResult


class FakeBackupManager(BackupManager):
    """Backup manager de teste."""

    def create(self, source: Path, destination: Path) -> BackupResult:
        return BackupResult(source=source, destination=destination)

    def restore(self, backup: Path, destination: Path) -> None:
        return None


def test_fake_backup_manager_creates_result() -> None:
    source = Path("/tmp/source")
    destination = Path("/tmp/backup")

    result = FakeBackupManager().create(source, destination)

    assert result.source == source
    assert result.destination == destination
