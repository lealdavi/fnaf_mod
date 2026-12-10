"""Testes da verificação de integridade por manifesto."""

import hashlib
from pathlib import Path

import pytest

from fnaf_mod.backup import BackupManifest, ManifestEntry
from fnaf_mod.errors import UnsafePathError
from fnaf_mod.integrity import ManifestIntegrityManager


def _write_manifest(directory: Path, entries: list[ManifestEntry]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "manifest.json"
    BackupManifest.create(directory, entries).save(path)
    return path


def test_clean_installation_has_no_issues(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    payload = b"MZ"
    (root / "game.exe").write_bytes(payload)
    manifest = _write_manifest(
        tmp_path / "backup",
        [ManifestEntry("game.exe", len(payload), hashlib.sha256(payload).hexdigest())],
    )

    assert ManifestIntegrityManager().verify(root, manifest) == ()


def test_modified_file_is_reported(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    (root / "game.exe").write_bytes(b"XX")
    manifest = _write_manifest(
        tmp_path / "backup",
        [ManifestEntry("game.exe", 2, hashlib.sha256(b"MZ").hexdigest())],
    )

    issues = ManifestIntegrityManager().verify(root, manifest)

    assert len(issues) == 1
    assert issues[0].actual == hashlib.sha256(b"XX").hexdigest()
    assert issues[0].expected == hashlib.sha256(b"MZ").hexdigest()
    assert issues[0].kind == "modified"


def test_missing_file_is_reported(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    manifest = _write_manifest(
        tmp_path / "backup",
        [ManifestEntry("game.exe", 2, hashlib.sha256(b"MZ").hexdigest())],
    )

    issues = ManifestIntegrityManager().verify(root, manifest)

    assert len(issues) == 1
    assert issues[0].actual is None
    assert issues[0].kind == "missing"


def test_nested_modified_file_is_reported(tmp_path: Path) -> None:
    root = tmp_path / "game"
    (root / "data").mkdir(parents=True)
    (root / "data" / "level.bin").write_bytes(b"changed")
    manifest = _write_manifest(
        tmp_path / "backup",
        [ManifestEntry("data/level.bin", 5, hashlib.sha256(b"level").hexdigest())],
    )

    issues = ManifestIntegrityManager().verify(root, manifest)

    assert [issue.path.name for issue in issues] == ["level.bin"]


def test_extra_file_is_ignored_by_default(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    (root / "game.exe").write_bytes(b"MZ")
    (root / "save.dat").write_bytes(b"save")
    manifest = _write_manifest(
        tmp_path / "backup",
        [ManifestEntry("game.exe", 2, hashlib.sha256(b"MZ").hexdigest())],
    )

    assert ManifestIntegrityManager().verify(root, manifest) == ()


def test_extra_file_is_reported_when_enabled(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    (root / "game.exe").write_bytes(b"MZ")
    (root / "save.dat").write_bytes(b"save")
    manifest = _write_manifest(
        tmp_path / "backup",
        [ManifestEntry("game.exe", 2, hashlib.sha256(b"MZ").hexdigest())],
    )

    issues = ManifestIntegrityManager().verify(root, manifest, include_extra=True)

    assert [(issue.path.name, issue.kind) for issue in issues] == [("save.dat", "extra")]


def test_backup_directory_is_not_reported_as_extra(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    (root / "game.exe").write_bytes(b"MZ")
    (root / ".fnaf-mod-backup").mkdir()
    (root / ".fnaf-mod-backup" / "manifest.json").write_text("{}", encoding="utf-8")
    manifest = _write_manifest(
        tmp_path / "backup",
        [ManifestEntry("game.exe", 2, hashlib.sha256(b"MZ").hexdigest())],
    )

    assert ManifestIntegrityManager().verify(root, manifest, include_extra=True) == ()


def test_traversal_entry_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    manifest = _write_manifest(
        tmp_path / "backup",
        [ManifestEntry("../escape.txt", 0, hashlib.sha256(b"").hexdigest())],
    )

    with pytest.raises(UnsafePathError):
        ManifestIntegrityManager().verify(root, manifest)
