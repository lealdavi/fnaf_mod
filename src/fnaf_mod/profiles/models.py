"""Modelos e carregamento de perfis de modificação."""

import json
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

TransformName = Literal[
    "swap_stereo_channels",
    "gain",
    "pitch_shift",
    "time_stretch",
    "echo",
    "normalize",
    "replace",
]


class ProfileOperation(BaseModel):
    """Operação de transformação aplicada a um arquivo do jogo."""

    model_config = ConfigDict(extra="forbid")

    target: str
    transform: TransformName
    params: dict[str, float | int | str] = Field(default_factory=dict)

    @field_validator("target")
    @classmethod
    def _validate_target(cls, value: str) -> str:
        """Garante que ``target`` seja um caminho POSIX relativo e seguro."""
        if not value.strip():
            raise ValueError("target não pode ser vazio.")
        if "\\" in value:
            raise ValueError("target deve usar separadores POSIX ('/').")

        posix_path = PurePosixPath(value)
        if posix_path.is_absolute():
            raise ValueError("target deve ser um caminho relativo.")
        if PureWindowsPath(value).drive:
            raise ValueError("target não pode conter unidade do Windows.")
        if any(part == ".." for part in posix_path.parts):
            raise ValueError("target não pode conter segmentos '..'.")
        return value


class ModProfile(BaseModel):
    """Perfil de modificação com operações determinísticas."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    seed: int
    description: str = Field(min_length=1)
    operations: list[ProfileOperation] = Field(min_length=1)


def load_profile(path: Path) -> ModProfile:
    """Carrega e valida um perfil JSON codificado em UTF-8.

    Raises:
        FileNotFoundError: se ``path`` não existir.
        ValueError: se o arquivo não for UTF-8, não contiver JSON válido ou não
            respeitar o esquema de perfil.
    """
    try:
        raw = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path} não está codificado em UTF-8: {exc}") from exc

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} não contém JSON válido: {exc}") from exc

    try:
        return ModProfile.model_validate(data)
    except ValidationError as exc:
        raise ValueError(f"{path} não é um perfil válido: {exc}") from exc
