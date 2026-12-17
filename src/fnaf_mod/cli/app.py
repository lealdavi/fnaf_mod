"""Aplicação de linha de comando do FNAF Mod."""

from __future__ import annotations

import json
import logging
from importlib.metadata import version as get_version
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from fnaf_mod.apply import (
    Transformation,
    TransformStep,
    apply_transformation,
    get_transformation,
)
from fnaf_mod.backup import BackupManifest, HashingBackupManager
from fnaf_mod.errors import (
    DetectionError,
    FnafModError,
    ManifestError,
    TransformationError,
    UnsafePathError,
)
from fnaf_mod.game_detector import FnafGameDetector
from fnaf_mod.integrity import ManifestIntegrityManager
from fnaf_mod.logger import configure_logging
from fnaf_mod.mod import ProfileTransformation
from fnaf_mod.paths import EXPECTED_MANIFEST_NAME, MANIFEST_NAME, backup_directory
from fnaf_mod.profiles import ProfileOperation, load_profile
from fnaf_mod.swap_generator import remove_swap_files
from fnaf_mod.swap_transformation import SwapTransformation
from fnaf_mod.transform_config import remove_transform_config
from fnaf_mod.transformations import load_transformations

app = typer.Typer(
    name="fnaf-mod",
    help="Ferramenta de detecção, backup e integridade para FNAF Mod.",
    no_args_is_help=True,
)

logger = logging.getLogger(__name__)

RootOption = Annotated[
    Path | None,
    typer.Option("--root", "-r", help="Raiz da instalação (padrão: diretório atual)."),
]
BackupOption = Annotated[
    Path | None,
    typer.Option("--backup", "-b", help="Diretório de backup (padrão: dentro da raiz)."),
]
JsonOption = Annotated[
    bool,
    typer.Option("--json", help="Emite a saída em JSON."),
]


@app.callback()
def main(
    log_file: Annotated[
        Path | None,
        typer.Option("--log-file", help="Grava os logs neste arquivo."),
    ] = None,
    log_level: Annotated[
        str,
        typer.Option("--log-level", help="Nível de log (DEBUG, INFO, ...)."),
    ] = "INFO",
    jsonl: Annotated[
        bool,
        typer.Option("--jsonl", help="Emite logs estruturados em JSON Lines."),
    ] = False,
) -> None:
    """Ferramenta de detecção, backup e integridade para FNAF Mod."""
    configure_logging(_parse_level(log_level), log_file, jsonl=jsonl)


@app.command()
def version() -> None:
    """Exibe a versão atual do projeto."""
    typer.echo(f"fnaf-mod {get_version('fnaf-mod')}")


@app.command()
def profiles(json_output: JsonOption = False) -> None:
    """Lista os perfis de modificação disponíveis."""
    try:
        loaded = load_transformations()
    except FnafModError as exc:
        _fail(exc, "profiles")

    payload = []
    for transformation in sorted(loaded, key=lambda item: item.name):
        if isinstance(transformation, SwapTransformation):
            payload.append({
                "name": transformation.profile.name,
                "version": transformation.profile.version,
                "description": transformation.profile.description,
                "operations": len(transformation.profile.operations),
                "type": "swap",
            })
        else:
            payload.append({
                "name": transformation.profile.name,
                "version": transformation.profile.version,
                "description": transformation.profile.description,
                "operations": len(transformation.profile.operations),
                "type": "file",
            })
    
    if json_output:
        typer.echo(json.dumps(payload, indent=2, ensure_ascii=False))
    elif not payload:
        typer.echo("Nenhum perfil encontrado.")
    else:
        for item in payload:
            operations = item["operations"]
            label = "operação" if operations == 1 else "operações"
            type_label = "[swap]" if item["type"] == "swap" else "[file]"
            typer.echo(f"{item['name']} (v{item['version']}) - {operations} {label} {type_label}")
            typer.echo(f"  {item['description']}")
    _log("profiles", "command_ok", profiles=len(payload))


@app.command()
def status(
    root: RootOption = None,
    backup: BackupOption = None,
    json_output: JsonOption = False,
) -> None:
    """Mostra o estado da instalação e do backup."""
    try:
        installation = FnafGameDetector(_resolve_root(root)).detect()
        _log("status", "command_start", root=str(installation.root))
        backup_dir = (backup or backup_directory(installation.root)).resolve()
        manifest_path = backup_dir / MANIFEST_NAME
        expected_path = backup_dir / EXPECTED_MANIFEST_NAME
        manifest = BackupManifest.load(manifest_path) if manifest_path.is_file() else None
        verify_path = expected_path if expected_path.is_file() else manifest_path
        issues = (
            ManifestIntegrityManager().verify(installation.root, verify_path)
            if verify_path.is_file()
            else ()
        )
    except FnafModError as exc:
        _fail(exc, "status")

    payload = {
        "root": str(installation.root),
        "executable": str(installation.executable) if installation.executable else None,
        "backup": str(backup_dir),
        "has_backup": manifest is not None,
        "has_expected": expected_path.is_file(),
        "file_count": len(manifest.entries) if manifest is not None else 0,
        "issues": len(issues),
    }
    if json_output:
        typer.echo(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        typer.echo(f"Raiz: {payload['root']}")
        typer.echo(f"Executável: {payload['executable'] or 'não encontrado'}")
        typer.echo(f"Backup: {payload['backup']}")
        typer.echo(f"Arquivos no manifesto: {payload['file_count']}")
        typer.echo(f"Divergências: {payload['issues']}")
    _log(
        "status",
        "command_ok",
        issues=len(issues),
        file_count=payload["file_count"],
    )
    if issues:
        raise typer.Exit(code=1)


@app.command()
def apply(
    root: RootOption = None,
    backup: BackupOption = None,
    transformation: Annotated[
        str,
        typer.Option(
            "--transformation",
            "-t",
            help="Nome de um perfil registrado (por exemplo: mirror-mode).",
        ),
    ] = "default",
    profile: Annotated[
        Path | None,
        typer.Option(
            "--profile",
            "-p",
            help="Aplica um arquivo JSON de perfil externo.",
        ),
    ] = None,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Mostra o plano sem escrever."),
    ] = False,
    yes: Annotated[
        bool,
        typer.Option("--yes", "-y", help="Não pedir confirmação."),
    ] = False,
) -> None:
    """Cria um backup e aplica uma transformação registrada."""
    try:
        installation = FnafGameDetector(_resolve_root(root)).detect()
        selected: Transformation
        if profile is not None:
            if transformation != "default":
                raise TransformationError("use apenas um de --profile ou --transformation por vez.")
            selected = _load_external_profile(profile)
        else:
            load_transformations()
            selected = get_transformation(transformation)
        _log(
            "apply",
            "command_start",
            root=str(installation.root),
            transformation=selected.name,
        )
        backup_dir = (backup or backup_directory(installation.root)).resolve()
        steps = selected.plan(installation)
        typer.echo(f"Plano para {installation.root}:")
        _print_plan(selected, steps)
        if dry_run:
            typer.echo(f"{len(steps)} arquivo(s) seriam escritos.")
            _log("apply", "dry_run", steps=len(steps))
            return
        if not yes and not typer.confirm(
            f"Aplicar {len(steps)} arquivo(s) em {installation.root}?",
            default=False,
        ):
            raise typer.Abort()
        result = apply_transformation(
            installation,
            steps,
            HashingBackupManager(),
            backup_dir,
        )
    except FnafModError as exc:
        _fail(exc, "apply")

    _log(
        "apply",
        "command_ok",
        steps=len(steps),
        backup=str(result.destination),
    )
    typer.echo(f"Backup: {result.destination} ({result.file_count} arquivo(s))")
    typer.echo(f"Transformação aplicada: {selected.name}")


@app.command()
def restore(
    root: RootOption = None,
    backup: BackupOption = None,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Mostra o que seria restaurado."),
    ] = False,
    yes: Annotated[
        bool,
        typer.Option("--yes", "-y", help="Não pedir confirmação."),
    ] = False,
) -> None:
    """Restaura a instalação a partir de um backup."""
    try:
        root_path = _resolve_root(root)
        if not root_path.is_dir():
            raise DetectionError(f"diretório não encontrado: {root_path}")
        backup_dir = (backup or backup_directory(root_path)).resolve()
        manifest = BackupManifest.load(backup_dir / MANIFEST_NAME)
        _log(
            "restore",
            "command_start",
            root=str(root_path),
            backup=str(backup_dir),
            files=len(manifest.entries),
        )
        if dry_run:
            typer.echo(f"{len(manifest.entries)} arquivo(s) seriam restaurados de {backup_dir}")
            _log("restore", "dry_run", files=len(manifest.entries))
            return
        if not yes and not typer.confirm(
            f"Restaurar {len(manifest.entries)} arquivo(s) em {root_path}?",
            default=False,
        ):
            raise typer.Abort()
        HashingBackupManager().restore(backup_dir, root_path)
        (backup_dir / EXPECTED_MANIFEST_NAME).unlink(missing_ok=True)
        # Remove swap_*.bin e transform_mode.txt gerados por swap transformations
        removed_swaps = remove_swap_files(root_path)
        removed_config = remove_transform_config(root_path)
    except FnafModError as exc:
        _fail(exc, "restore")

    _log("restore", "command_ok", files=len(manifest.entries))
    typer.echo(f"Restaurado de {backup_dir} ({len(manifest.entries)} arquivo(s))")


@app.command()
def verify(
    root: RootOption = None,
    backup: BackupOption = None,
    json_output: JsonOption = False,
    include_extra: Annotated[
        bool,
        typer.Option(
            "--include-extra",
            help="Também reporta arquivos não previstos no manifesto.",
        ),
    ] = False,
) -> None:
    """Verifica a integridade dos arquivos contra o manifesto."""
    try:
        root_path = _resolve_root(root)
        backup_dir = (backup or backup_directory(root_path)).resolve()
        _log("verify", "command_start", root=str(root_path), backup=str(backup_dir))
        expected_path = backup_dir / EXPECTED_MANIFEST_NAME
        manifest_path = expected_path if expected_path.is_file() else backup_dir / MANIFEST_NAME
        if not manifest_path.is_file():
            raise ManifestError(f"manifesto não encontrado em {backup_dir}")
        issues = ManifestIntegrityManager().verify(
            root_path,
            manifest_path,
            include_extra=include_extra,
        )
    except FnafModError as exc:
        _fail(exc, "verify")

    payload = [
        {
            "path": str(issue.path),
            "kind": issue.kind,
            "expected": issue.expected,
            "actual": issue.actual,
        }
        for issue in issues
    ]
    if json_output:
        typer.echo(json.dumps(payload, indent=2, ensure_ascii=False))
    elif not issues:
        typer.echo("Integridade OK")
    else:
        for issue in issues:
            typer.echo(f"{issue.kind.upper()}: {issue.path}")
    _log("verify", "command_ok", issues=len(issues))
    if issues:
        raise typer.Exit(code=1)


def _resolve_root(root: Path | None) -> Path:
    return (root or Path.cwd()).expanduser()


def _load_external_profile(path: Path) -> ProfileTransformation:
    """Carrega um perfil externo e usa sua pasta como raiz de assets."""
    profile_path = path.expanduser()
    try:
        profile = load_profile(profile_path)
    except (OSError, ValueError) as exc:
        raise TransformationError(
            f"não foi possível carregar o perfil {profile_path}: {exc}"
        ) from exc
    return ProfileTransformation(profile, profile_path.resolve().parent)


def _describe_operation(operation: ProfileOperation) -> str:
    """Formata uma operação para o preview da CLI."""
    if not operation.params:
        return operation.transform
    params = ", ".join(f"{key}={value}" for key, value in sorted(operation.params.items()))
    return f"{operation.transform}({params})"


def _print_plan(selected: Transformation, steps: tuple[TransformStep, ...]) -> None:
    """Mostra os alvos e as operações que serão executadas."""
    typer.echo(f"  {len(steps)} arquivo(s)")
    if isinstance(selected, ProfileTransformation):
        for target, operations in selected.grouped_operations():
            chain = " -> ".join(_describe_operation(operation) for operation in operations)
            typer.echo(f"  {target}: {chain}")
    elif isinstance(selected, SwapTransformation):
        for step in steps:
            if step.path.endswith(".bin"):
                buffer_size = step.path.replace("swap_", "").replace(".bin", "")
                typer.echo(f"  {step.path}: substituição de buffer ({buffer_size} bytes)")
            elif step.path == "transform_mode.txt":
                content = step.payload.decode("utf-8").strip()
                typer.echo(f"  {step.path}: transformações em runtime")
                for line in content.split("\n"):
                    if line:
                        buffer_size, mode = line.split(":")
                        typer.echo(f"    - buffer {buffer_size}: {mode}")
    else:
        for step in steps:
            typer.echo(f"  {step.path}")


def _parse_level(value: str) -> int:
    level = getattr(logging, value.upper(), None)
    if not isinstance(level, int):
        raise typer.BadParameter(f"nível de log inválido: {value}")
    return level


def _exit_code(error: FnafModError) -> int:
    if isinstance(error, UnsafePathError):
        return 3
    if isinstance(error, (DetectionError, ManifestError, TransformationError)):
        return 2
    return 4


def _log(command: str, event: str, **fields: object) -> None:
    logger.info(
        "%s: %s",
        command,
        event,
        extra={"fields": {"command": command, "event": event, **fields}},
    )


def _fail(error: FnafModError, command: str) -> NoReturn:
    logger.error(
        "%s: command_failed",
        command,
        extra={
            "fields": {
                "command": command,
                "event": "command_failed",
                "error": str(error),
                "error_type": type(error).__name__,
            }
        },
    )
    typer.secho(f"erro: {error}", fg=typer.colors.RED, err=True)
    raise typer.Exit(code=_exit_code(error))
