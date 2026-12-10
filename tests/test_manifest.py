"""Testes do manifesto de backup."""

from pathlib import Path

import pytest

from fnaf_mod.backup import BackupManifest, ManifestEntry
from fnaf_mod.errors import ManifestError


def test_manifest_round_trip_sorts_entries(tmp_path: Path) -> None:
    manifest = BackupManifest.create(
        tmp_path,
        [
            ManifestEntry(path="b.txt", size=2, sha256="a" * 64),
            ManifestEntry(path="a.txt", size=1, sha256="b" * 64),
        ],
    )
    path = tmp_path / "manifest.json"

    manifest.save(path)
    loaded = BackupManifest.load(path)

    assert loaded == manifest
    assert [entry.path for entry in loaded.entries] == ["a.txt", "b.txt"]


def test_load_missing_manifest_raises(tmp_path: Path) -> None:
    with pytest.raises(ManifestError, match="não encontrado"):
        BackupManifest.load(tmp_path / "missing.json")


def test_invalid_json_raises(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    path.write_text("{", encoding="utf-8")

    with pytest.raises(ManifestError, match="inválido"):
        BackupManifest.load(path)


def test_unsupported_schema_raises(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    path.write_text(
        '{"schema": 99, "root": ".", "created_at": "now", "entries": []}',
        encoding="utf-8",
    )

    with pytest.raises(ManifestError, match="não suportada"):
        BackupManifest.load(path)


def test_entry_with_invalid_size_raises(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    path.write_text(
        '{"schema": 1, "root": ".", "created_at": "now", '
        '"entries": [{"path": "a.txt", "size": -1, "sha256": "' + "a" * 64 + '"}]}',
        encoding="utf-8",
    )

    with pytest.raises(ManifestError, match="tamanho inválido"):
        BackupManifest.load(path)


def test_entry_with_invalid_hash_raises(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    path.write_text(
        '{"schema": 1, "root": ".", "created_at": "now", '
        '"entries": [{"path": "a.txt", "size": 1, "sha256": "' + "z" * 64 + '"}]}',
        encoding="utf-8",
    )

    with pytest.raises(ManifestError, match="hash inválido"):
        BackupManifest.load(path)
