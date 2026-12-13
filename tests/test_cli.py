"""Testes da interface de linha de comando."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from fnaf_mod import apply as apply_module
from fnaf_mod.apply import Transformation, TransformStep
from fnaf_mod.backup import BackupManifest, ManifestEntry
from fnaf_mod.cli.app import app
from fnaf_mod.game_detector import GameInstallation
from fnaf_mod.paths import FILES_DIR_NAME, MANIFEST_NAME

PRIMARY = "FiveNightsatFreddys4.exe"


class FakeTransformation(Transformation):
    """Transformação usada nos testes de CLI."""

    name = "fake"

    def plan(self, installation: GameInstallation) -> tuple[TransformStep, ...]:
        return (TransformStep(PRIMARY, b"mod"),)


@pytest.fixture
def installed_game(tmp_path: Path) -> Path:
    (tmp_path / PRIMARY).write_bytes(b"MZ")
    return tmp_path


def _combined(result: object) -> str:
    output = getattr(result, "output", "")
    stderr = getattr(result, "stderr", "")
    return f"{output}{stderr}"


def test_version_command(cli_runner: CliRunner) -> None:
    result = cli_runner.invoke(app, ["version"])

    assert result.exit_code == 0
    assert "fnaf-mod 1.0.0" in result.stdout


def test_help_lists_all_commands(cli_runner: CliRunner) -> None:
    result = cli_runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    for command in ("version", "profiles", "status", "apply", "restore", "verify"):
        assert command in result.stdout


def test_status_reports_detected_installation(cli_runner: CliRunner, installed_game: Path) -> None:
    result = cli_runner.invoke(app, ["status", "--root", str(installed_game), "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["root"] == str(installed_game.resolve())
    assert payload["executable"].endswith(PRIMARY)
    assert payload["has_backup"] is False


def test_status_fails_for_missing_directory(cli_runner: CliRunner, tmp_path: Path) -> None:
    result = cli_runner.invoke(app, ["status", "--root", str(tmp_path / "missing")])

    assert result.exit_code == 2
    assert "não encontrado" in _combined(result)


def test_apply_without_registered_transformation_fails(
    cli_runner: CliRunner, installed_game: Path
) -> None:
    result = cli_runner.invoke(app, ["apply", "--root", str(installed_game), "--yes"])

    assert result.exit_code == 2
    assert "não registrada" in _combined(result)


def test_apply_dry_run_does_not_write(
    cli_runner: CliRunner, installed_game: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(apply_module._REGISTRY, "fake", FakeTransformation())

    result = cli_runner.invoke(
        app,
        ["apply", "--root", str(installed_game), "--transformation", "fake", "--dry-run"],
    )

    assert result.exit_code == 0
    assert (installed_game / PRIMARY).read_bytes() == b"MZ"
    assert PRIMARY in result.stdout


def test_apply_then_verify_is_clean(
    cli_runner: CliRunner, installed_game: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(apply_module._REGISTRY, "fake", FakeTransformation())

    applied = cli_runner.invoke(
        app,
        ["apply", "--root", str(installed_game), "--transformation", "fake", "--yes"],
    )
    verified = cli_runner.invoke(app, ["verify", "--root", str(installed_game)])

    assert applied.exit_code == 0
    assert (installed_game / PRIMARY).read_bytes() == b"mod"
    assert verified.exit_code == 0
    assert "Integridade OK" in verified.stdout


def test_verify_reports_modified_file(
    cli_runner: CliRunner, installed_game: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(apply_module._REGISTRY, "fake", FakeTransformation())
    cli_runner.invoke(
        app,
        ["apply", "--root", str(installed_game), "--transformation", "fake", "--yes"],
    )
    (installed_game / PRIMARY).write_bytes(b"tampered")

    result = cli_runner.invoke(app, ["verify", "--root", str(installed_game), "--json"])

    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert payload[0]["path"].endswith(PRIMARY)
    assert payload[0]["kind"] == "modified"


def test_verify_reports_extra_files_only_with_flag(
    cli_runner: CliRunner, installed_game: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(apply_module._REGISTRY, "fake", FakeTransformation())
    cli_runner.invoke(
        app,
        ["apply", "--root", str(installed_game), "--transformation", "fake", "--yes"],
    )
    (installed_game / "save.dat").write_bytes(b"save")

    without_flag = cli_runner.invoke(app, ["verify", "--root", str(installed_game)])
    with_flag = cli_runner.invoke(
        app,
        ["verify", "--root", str(installed_game), "--include-extra", "--json"],
    )

    assert without_flag.exit_code == 0
    assert with_flag.exit_code == 1
    payload = json.loads(with_flag.stdout)
    assert [(item["kind"], item["path"].rsplit("/", 1)[-1]) for item in payload] == [
        ("extra", "save.dat")
    ]


def test_verify_without_manifest_fails(cli_runner: CliRunner, installed_game: Path) -> None:
    result = cli_runner.invoke(app, ["verify", "--root", str(installed_game)])

    assert result.exit_code == 2
    assert "manifesto não encontrado" in _combined(result)


def test_restore_returns_original_files(
    cli_runner: CliRunner, installed_game: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(apply_module._REGISTRY, "fake", FakeTransformation())
    cli_runner.invoke(
        app,
        ["apply", "--root", str(installed_game), "--transformation", "fake", "--yes"],
    )

    result = cli_runner.invoke(app, ["restore", "--root", str(installed_game), "--yes"])

    assert result.exit_code == 0
    assert (installed_game / PRIMARY).read_bytes() == b"MZ"


def test_restore_corrupted_backup_fails(
    cli_runner: CliRunner, installed_game: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(apply_module._REGISTRY, "fake", FakeTransformation())
    cli_runner.invoke(
        app,
        ["apply", "--root", str(installed_game), "--transformation", "fake", "--yes"],
    )
    backup_file = installed_game / ".fnaf-mod-backup" / "files" / PRIMARY
    backup_file.write_bytes(b"corrupted")

    result = cli_runner.invoke(app, ["restore", "--root", str(installed_game), "--yes"])

    assert result.exit_code == 4
    assert "corrompido" in _combined(result)


def test_restore_unsafe_path_exits_with_code_3(cli_runner: CliRunner, installed_game: Path) -> None:
    backup = installed_game / ".fnaf-mod-backup"
    (backup / FILES_DIR_NAME).mkdir(parents=True)
    entry = ManifestEntry(path="../escape.txt", size=0, sha256="a" * 64)
    BackupManifest.create(installed_game, [entry]).save(backup / MANIFEST_NAME)

    # Silencia o log de diagnóstico para checar apenas a saída voltada ao usuário.
    result = cli_runner.invoke(
        app,
        ["--log-level", "CRITICAL", "restore", "--root", str(installed_game), "--yes"],
    )

    assert result.exit_code == 3
    combined = _combined(result)
    assert "erro: caminho inválido" in combined
    assert "Traceback" not in combined


def test_log_file_is_created(cli_runner: CliRunner, installed_game: Path, tmp_path: Path) -> None:
    log_path = tmp_path / "logs" / "app.jsonl"

    result = cli_runner.invoke(
        app,
        [
            "--log-file",
            str(log_path),
            "--jsonl",
            "status",
            "--root",
            str(installed_game),
        ],
    )

    assert result.exit_code == 0
    lines = log_path.read_text(encoding="utf-8").splitlines()
    events = [json.loads(line)["event"] for line in lines]
    assert "command_start" in events
    assert "command_ok" in events
