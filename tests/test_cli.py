"""Testes da interface de linha de comando."""

from typer.testing import CliRunner

from fnaf_mod.cli.app import app


def test_version_command(cli_runner: CliRunner) -> None:
    result = cli_runner.invoke(app, ["version"])

    assert result.exit_code == 0
    assert "fnaf-mod 0.1.0" in result.stdout


def test_help_lists_version_command(cli_runner: CliRunner) -> None:
    result = cli_runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "version" in result.stdout
