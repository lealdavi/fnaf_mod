"""Gerenciamento de backups."""

from fnaf_mod.backup.hashing import HashingBackupManager
from fnaf_mod.backup.manager import BackupManager, BackupResult
from fnaf_mod.backup.manifest import BackupManifest, ManifestEntry

__all__ = [
    "BackupManager",
    "BackupManifest",
    "BackupResult",
    "HashingBackupManager",
    "ManifestEntry",
]
