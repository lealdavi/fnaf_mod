"""Transformações declarativas baseadas em perfis de modificação."""

from __future__ import annotations

import shutil
import tempfile
import wave
from collections.abc import Mapping
from pathlib import Path

from fnaf_mod.apply import Transformation, TransformStep
from fnaf_mod.audio import (
    apply_echo,
    apply_gain,
    normalize_audio,
    pitch_shift,
    swap_stereo_channels,
    time_stretch,
)
from fnaf_mod.errors import TransformationError, UnsafePathError
from fnaf_mod.fs import ensure_within, safe_relative_path
from fnaf_mod.game_detector.detector import GameInstallation
from fnaf_mod.profiles import ModProfile, ProfileOperation


def _require_params(
    operation: ProfileOperation,
    allowed: frozenset[str],
) -> None:
    """Recusa parâmetros desconhecidos para uma operação."""
    unknown = set(operation.params) - allowed
    if unknown:
        names = ", ".join(sorted(unknown))
        raise TransformationError(
            f"parâmetros não suportados para {operation.transform!r} "
            f"em {operation.target!r}: {names}"
        )


def _number(
    params: Mapping[str, float | int | str],
    key: str,
    *,
    default: float | None = None,
) -> float:
    """Lê um parâmetro numérico obrigatório ou com valor padrão."""
    if key not in params:
        if default is None:
            raise TransformationError(f"parâmetro obrigatório ausente: {key!r}")
        return default

    value = params[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TransformationError(f"parâmetro {key!r} deve ser numérico.")
    return float(value)


def _validate_wav(path: Path) -> None:
    """Valida um WAV PCM de 16 bits mono ou estéreo."""
    try:
        with wave.open(str(path), "rb") as reader:
            if reader.getcomptype() != "NONE":
                raise TransformationError(
                    f"{path} usa compressão {reader.getcomptype()!r}; apenas PCM é suportado."
                )
            if reader.getsampwidth() != 2:
                raise TransformationError(
                    f"{path} usa {reader.getsampwidth() * 8} bits por amostra; "
                    "apenas 16 bits são suportados."
                )
            if reader.getnchannels() not in (1, 2):
                raise TransformationError(
                    f"{path} tem {reader.getnchannels()} canal(is); "
                    "apenas mono ou estéreo são suportados."
                )
            if reader.getnframes() == 0:
                raise TransformationError(f"{path} não contém amostras de áudio.")
    except (wave.Error, EOFError) as exc:
        raise TransformationError(f"{path} não é um arquivo WAV válido: {exc}") from exc


class ProfileTransformation(Transformation):
    """Executa as operações de um perfil sobre os arquivos da instalação."""

    def __init__(self, profile: ModProfile, asset_root: Path) -> None:
        self.profile = profile
        self.asset_root = asset_root.resolve()
        self.name = profile.name

    def grouped_operations(self) -> tuple[tuple[str, tuple[ProfileOperation, ...]], ...]:
        """Agrupa operações por alvo preservando a ordem de execução."""
        grouped: dict[str, list[ProfileOperation]] = {}
        for operation in self.profile.operations:
            grouped.setdefault(operation.target, []).append(operation)
        return tuple((target, tuple(operations)) for target, operations in grouped.items())

    def plan(self, installation: GameInstallation) -> tuple[TransformStep, ...]:
        """Aplica as operações encadeadas e retorna os bytes finais por alvo."""
        root = installation.root.resolve()
        try:
            with tempfile.TemporaryDirectory(prefix="fnaf-mod-profile-") as temporary:
                workspace = Path(temporary)
                steps: list[TransformStep] = []
                for index, (target, operations) in enumerate(self.grouped_operations()):
                    current = workspace / f"{index}-input.wav"
                    shutil.copyfile(self._target_path(root, target), current)
                    for operation_index, operation in enumerate(operations):
                        destination = workspace / f"{index}-{operation_index}.wav"
                        self._apply_operation(operation, current, destination)
                        current = destination
                    steps.append(TransformStep(path=target, payload=current.read_bytes()))
                return tuple(steps)
        except (FileNotFoundError, ValueError, OSError) as exc:
            raise TransformationError(f"falha ao aplicar o perfil {self.name!r}: {exc}") from exc

    def _target_path(self, root: Path, target: str) -> Path:
        """Resolve e valida um alvo dentro da raiz da instalação."""
        try:
            relative = safe_relative_path(target)
            path = ensure_within(root, root / relative)
        except UnsafePathError as exc:
            raise TransformationError(f"alvo inválido no perfil {self.name!r}: {exc}") from exc
        if not path.is_file():
            raise TransformationError(f"arquivo alvo não encontrado: {target}")
        return path

    def _resolve_asset(self, raw: str) -> Path:
        """Resolve o asset de uma operação ``replace``."""
        asset = Path(raw)
        candidates = (
            [asset] if asset.is_absolute() else [self.asset_root / asset, Path.cwd() / asset]
        )
        for candidate in candidates:
            if candidate.is_file():
                return candidate.resolve()
        raise TransformationError(f"asset de substituição não encontrado: {raw}")

    def _apply_operation(
        self,
        operation: ProfileOperation,
        source: Path,
        destination: Path,
    ) -> None:
        """Executa uma operação entre dois arquivos temporários."""
        params = operation.params
        match operation.transform:
            case "swap_stereo_channels":
                _require_params(operation, frozenset())
                swap_stereo_channels(source, destination)
            case "gain":
                _require_params(operation, frozenset({"factor"}))
                apply_gain(source, destination, _number(params, "factor"))
            case "pitch_shift":
                _require_params(operation, frozenset({"semitones"}))
                pitch_shift(source, destination, _number(params, "semitones"))
            case "time_stretch":
                _require_params(operation, frozenset({"rate"}))
                time_stretch(source, destination, _number(params, "rate"))
            case "echo":
                _require_params(operation, frozenset({"delay_ms", "decay"}))
                apply_echo(
                    source,
                    destination,
                    delay_ms=_number(params, "delay_ms", default=180.0),
                    decay=_number(params, "decay", default=0.4),
                )
            case "normalize":
                _require_params(operation, frozenset({"target_peak"}))
                normalize_audio(
                    source,
                    destination,
                    target_peak=_number(params, "target_peak", default=0.95),
                )
            case "replace":
                _require_params(operation, frozenset({"asset"}))
                raw_asset = params.get("asset")
                if not isinstance(raw_asset, str) or not raw_asset.strip():
                    raise TransformationError(
                        f"operação 'replace' em {operation.target!r} exige o parâmetro 'asset'."
                    )
                asset = self._resolve_asset(raw_asset)
                _validate_wav(asset)
                shutil.copyfile(asset, destination)
