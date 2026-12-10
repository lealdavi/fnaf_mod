"""Testes dos utilitários de sistema de arquivos."""

import hashlib
from pathlib import Path

import pytest

from fnaf_mod.errors import UnsafePathError
from fnaf_mod.fs import atomic_write_bytes, ensure_within, sha256_file


def test_sha256_matches_reference(tmp_path: Path) -> None:
    path = tmp_path / "data.bin"
    path.write_bytes(b"abc")

    assert sha256_file(path) == hashlib.sha256(b"abc").hexdigest()


def test_atomic_write_creates_parent_directories(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "file.txt"

    atomic_write_bytes(path, b"content")

    assert path.read_bytes() == b"content"


def test_atomic_write_replaces_content_without_leftovers(tmp_path: Path) -> None:
    path = tmp_path / "file.txt"

    atomic_write_bytes(path, b"first")
    atomic_write_bytes(path, b"second")

    assert path.read_bytes() == b"second"
    assert [entry.name for entry in path.parent.iterdir()] == ["file.txt"]


def test_atomic_write_preserves_existing_mode(tmp_path: Path) -> None:
    path = tmp_path / "game.exe"
    path.write_bytes(b"old")
    path.chmod(0o755)

    atomic_write_bytes(path, b"new")

    assert path.stat().st_mode & 0o777 == 0o755


def test_ensure_within_returns_resolved_path(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b.txt"

    assert ensure_within(tmp_path, target) == target.resolve()


def test_ensure_within_rejects_escape(tmp_path: Path) -> None:
    with pytest.raises(UnsafePathError):
        ensure_within(tmp_path, tmp_path / ".." / "escape.txt")
