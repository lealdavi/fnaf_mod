"""Fixtures compartilhadas."""

import pytest
from typer.testing import CliRunner


@pytest.fixture
def cli_runner() -> CliRunner:
    """Fornece um executor de comandos Typer."""
    return CliRunner()
