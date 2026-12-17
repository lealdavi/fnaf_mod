"""Modelos para profiles de swap (interceptação via dsound.dll)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

TransformName = Literal[
    "replace",  # Substitui buffer por WAV
    "swap_stereo",  # Inverte canais estéreo em runtime
    "swap_stereo_channels",  # Alias para swap_stereo (compatibilidade)
    "gain",  # Aplica ganho ao buffer
    "invert",  # Inverte polaridade do sinal
    "unreliable",  # Cadeia composta global (ganho, taxa, pitch, eco)
]


class SwapOperation(BaseModel):
    """Operação de substituição de buffer."""

    model_config = ConfigDict(extra="forbid")

    buffer_size: int = Field(description="Tamanho do buffer em bytes (9600, 105840 ou 211680)")
    transform: TransformName = Field(description="Tipo de transformação a aplicar")
    params: dict[str, float | int | str] = Field(
        default_factory=dict,
        description="Parâmetros da transformação (ex: asset para replace)"
    )

    @field_validator("buffer_size")
    @classmethod
    def _validate_buffer_size(cls, value: int) -> int:
        """Garante que buffer_size seja um dos tamanhos conhecidos."""
        if value not in {9600, 105840, 211680}:
            raise ValueError(
                f"buffer_size deve ser 9600, 105840 ou 211680, não {value}"
            )
        return value


class SwapProfile(BaseModel):
    """Perfil de substituição de buffers via dsound.dll."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    seed: int
    description: str = Field(min_length=1)
    operations: list[SwapOperation] = Field(min_length=1)


def load_swap_profile(path: Path) -> SwapProfile:
    """Carrega e valida um profile de swap JSON codificado em UTF-8."""
    try:
        raw = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path} não está codificado em UTF-8: {exc}") from exc

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} não contém JSON válido: {exc}") from exc

    try:
        return SwapProfile.model_validate(data)
    except ValidationError as exc:
        raise ValueError(f"{path} não é um profile de swap válido: {exc}") from exc
