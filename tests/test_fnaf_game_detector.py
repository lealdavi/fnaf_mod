"""Testes do detector concreto de FNAF 4."""

from pathlib import Path

import pytest

from fnaf_mod.errors import DetectionError
from fnaf_mod.game_detector import FnafGameDetector
from fnaf_mod.game_detector.fnaf import HALLOWEEN_EXECUTABLE, PRIMARY_EXECUTABLE


def test_detects_primary_executable(tmp_path: Path) -> None:
    (tmp_path / PRIMARY_EXECUTABLE).write_bytes(b"MZ")

    installation = FnafGameDetector(tmp_path).detect()

    assert installation.root == tmp_path.resolve()
    assert installation.executable == tmp_path / PRIMARY_EXECUTABLE


def test_detects_halloween_when_primary_is_missing(tmp_path: Path) -> None:
    (tmp_path / HALLOWEEN_EXECUTABLE).write_bytes(b"MZ")

    installation = FnafGameDetector(tmp_path).detect()

    assert installation.executable is not None
    assert installation.executable.name == HALLOWEEN_EXECUTABLE


def test_prefers_primary_when_both_exist(tmp_path: Path) -> None:
    (tmp_path / PRIMARY_EXECUTABLE).write_bytes(b"MZ")
    (tmp_path / HALLOWEEN_EXECUTABLE).write_bytes(b"MZ")

    installation = FnafGameDetector(tmp_path).detect()

    assert installation.executable is not None
    assert installation.executable.name == PRIMARY_EXECUTABLE


def test_matches_executable_case_insensitively(tmp_path: Path) -> None:
    (tmp_path / PRIMARY_EXECUTABLE.lower()).write_bytes(b"MZ")

    installation = FnafGameDetector(tmp_path).detect()

    assert installation.executable is not None
    assert installation.executable.name == PRIMARY_EXECUTABLE.lower()


def test_ignores_executable_that_is_a_directory(tmp_path: Path) -> None:
    (tmp_path / PRIMARY_EXECUTABLE).mkdir()

    with pytest.raises(DetectionError, match="nenhum executável"):
        FnafGameDetector(tmp_path).detect()


def test_missing_executable_raises(tmp_path: Path) -> None:
    with pytest.raises(DetectionError, match="nenhum executável"):
        FnafGameDetector(tmp_path).detect()


def test_missing_directory_raises(tmp_path: Path) -> None:
    with pytest.raises(DetectionError, match="não encontrado"):
        FnafGameDetector(tmp_path / "missing").detect()


def test_path_that_is_a_file_raises(tmp_path: Path) -> None:
    file_path = tmp_path / "game.exe"
    file_path.write_bytes(b"MZ")

    with pytest.raises(DetectionError, match="não é um diretório"):
        FnafGameDetector(file_path).detect()
