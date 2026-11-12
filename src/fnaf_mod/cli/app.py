"""Aplicação de linha de comando do FNAF Mod."""

from importlib.metadata import version as get_version

import typer

app = typer.Typer(
    name="fnaf-mod",
    help="Ferramenta de detecção, backup e integridade para FNAF Mod.",
    no_args_is_help=True,
)


@app.callback()
def main() -> None:
    """Ferramenta de detecção, backup e integridade para FNAF Mod."""


@app.command()
def version() -> None:
    """Exibe a versão atual do projeto."""
    typer.echo(f"fnaf-mod {get_version('fnaf-mod')}")
