"""Testes do backup em disco com hashes."""

import hashlib
import json
from pathlib import Path

import pytest

from fnaf_mod.backup import BackupManifest, HashingBackupManager, ManifestEntry
from fnaf_mod.errors import BackupError, ManifestError, RestoreError, UnsafePathError
from fnaf_mod.paths import FILES_DIR_NAME, MANIFEST_NAME


def test_create_copies_files_and_builds_manifest(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    (root / "game.exe").write_bytes(b"MZ")
    (root / "data").mkdir()
    (root / "data" / "level.bin").write_bytes(b"level")
    backup = tmp_path / "backup"

    result = HashingBackupManager().create(root, backup)

    assert result.source == root.resolve()
    assert result.destination == backup.resolve()
    assert result.manifest == backup.resolve() / MANIFEST_NAME
    assert result.file_count == 2
    assert (backup / FILES_DIR_NAME / "game.exe").read_bytes() == b"MZ"
    assert (backup / FILES_DIR_NAME / "data" / "level.bin").read_bytes() == b"level"
    manifest = BackupManifest.load(backup / MANIFEST_NAME)
    assert [entry.path for entry in manifest.entries] == ["data/level.bin", "game.exe"]
    by_path = {entry.path: entry for entry in manifest.entries}
    assert by_path["game.exe"].sha256 == hashlib.sha256(b"MZ").hexdigest()
    assert by_path["game.exe"].size == 2


def test_create_excludes_the_backup_directory(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    (root / "game.exe").write_bytes(b"MZ")
    backup = root / ".fnaf-mod-backup"
    backup.mkdir()
    (backup / "stale.txt").write_text("old", encoding="utf-8")

    result = HashingBackupManager().create(root, backup)

    manifest = BackupManifest.load(backup / MANIFEST_NAME)
    assert result.file_count == 1
    assert [entry.path for entry in manifest.entries] == ["game.exe"]


def test_create_rejects_missing_source(tmp_path: Path) -> None:
    with pytest.raises(BackupError, match="não encontrado"):
        HashingBackupManager().create(tmp_path / "missing", tmp_path / "backup")


def test_create_rejects_destination_equal_to_root(tmp_path: Path) -> None:
    with pytest.raises(BackupError, match="própria instalação"):
        HashingBackupManager().create(tmp_path, tmp_path)


def test_create_rejects_destination_that_contains_root(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()

    with pytest.raises(BackupError, match="conter a instalação"):
        HashingBackupManager().create(root, tmp_path)


def test_restore_round_trip(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    (root / "game.exe").write_bytes(b"original")
    (root / "extra.txt").write_text("extra", encoding="utf-8")
    backup = tmp_path / "backup"
    manager = HashingBackupManager()
    manager.create(root, backup)

    (root / "game.exe").write_bytes(b"modified")
    (root / "extra.txt").unlink()

    manager.restore(backup, root)

    assert (root / "game.exe").read_bytes() == b"original"
    assert (root / "extra.txt").read_text(encoding="utf-8") == "extra"


def test_restore_rejects_corrupted_backup_file(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    (root / "game.exe").write_bytes(b"original")
    backup = tmp_path / "backup"
    HashingBackupManager().create(root, backup)
    (backup / FILES_DIR_NAME / "game.exe").write_bytes(b"tampered")

    with pytest.raises(RestoreError, match="corrompido"):
        HashingBackupManager().restore(backup, root)


def test_restore_preflights_all_hashes_before_writing(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    (root / "a.txt").write_bytes(b"a")
    (root / "b.txt").write_bytes(b"b")
    backup = tmp_path / "backup"
    HashingBackupManager().create(root, backup)
    (backup / FILES_DIR_NAME / "b.txt").write_bytes(b"corrupted")
    (root / "a.txt").write_bytes(b"changed")

    with pytest.raises(RestoreError, match="corrompido"):
        HashingBackupManager().restore(backup, root)

    assert (root / "a.txt").read_bytes() == b"changed"


def test_restore_rejects_path_traversal(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    backup = tmp_path / "backup"
    (backup / FILES_DIR_NAME).mkdir(parents=True)
    entry = ManifestEntry(path="../escape.txt", size=0, sha256="a" * 64)
    BackupManifest.create(tmp_path, [entry]).save(backup / MANIFEST_NAME)

    with pytest.raises(UnsafePathError, match="inválido"):
        HashingBackupManager().restore(backup, root)


def test_restore_rejects_absolute_path(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    backup = tmp_path / "backup"
    (backup / FILES_DIR_NAME).mkdir(parents=True)
    entry = ManifestEntry(path="/etc/passwd", size=0, sha256="a" * 64)
    BackupManifest.create(tmp_path, [entry]).save(backup / MANIFEST_NAME)

    with pytest.raises(UnsafePathError, match="inválido"):
        HashingBackupManager().restore(backup, root)


def test_restore_rejects_windows_drive_path(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    backup = tmp_path / "backup"
    (backup / FILES_DIR_NAME).mkdir(parents=True)
    entry = ManifestEntry(path="C:/evil.txt", size=0, sha256="a" * 64)
    BackupManifest.create(tmp_path, [entry]).save(backup / MANIFEST_NAME)

    with pytest.raises(UnsafePathError, match="inválido"):
        HashingBackupManager().restore(backup, root)


def test_restore_requires_files_directory(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    backup = tmp_path / "backup"
    backup.mkdir()
    BackupManifest.create(tmp_path, []).save(backup / MANIFEST_NAME)

    with pytest.raises(RestoreError, match="ausente"):
        HashingBackupManager().restore(backup, root)


def test_restore_rejects_tampered_manifest_hash(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    (root / "game.exe").write_bytes(b"original")
    backup = tmp_path / "backup"
    HashingBackupManager().create(root, backup)
    manifest_path = backup / MANIFEST_NAME
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["entries"][0]["sha256"] = hashlib.sha256(b"tampered").hexdigest()
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(RestoreError, match="corrompido"):
        HashingBackupManager().restore(backup, root)

    assert (backup / FILES_DIR_NAME / "game.exe").read_bytes() == b"original"


def test_restore_requires_manifest(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    backup = tmp_path / "backup"
    (backup / FILES_DIR_NAME).mkdir(parents=True)

    with pytest.raises(ManifestError, match="não encontrado"):
        HashingBackupManager().restore(backup, root)


def test_restore_requires_backup_file(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    backup = tmp_path / "backup"
    (backup / FILES_DIR_NAME).mkdir(parents=True)
    entry = ManifestEntry(
        path="game.exe",
        size=2,
        sha256=hashlib.sha256(b"MZ").hexdigest(),
    )
    BackupManifest.create(tmp_path, [entry]).save(backup / MANIFEST_NAME)

    with pytest.raises(RestoreError, match="ausente"):
        HashingBackupManager().restore(backup, root)
