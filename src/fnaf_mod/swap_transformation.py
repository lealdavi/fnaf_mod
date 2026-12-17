"""Transformação que gera swap_*.bin ou transform_mode.txt para interceptação via dsound.dll."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from fnaf_mod.apply import Transformation, TransformStep
from fnaf_mod.errors import TransformationError
from fnaf_mod.swap_generator import wav_to_swap_bin
from fnaf_mod.swap_profiles import SwapProfile
from fnaf_mod.transform_config import create_transform_config


class SwapTransformation(Transformation):
    """Gera swap_*.bin ou transform_mode.txt a partir de um profile de swap."""

    def __init__(self, profile: SwapProfile, asset_root: Path) -> None:
        self.profile = profile
        self.asset_root = asset_root.resolve()
        self.name = profile.name

    def plan(self, installation: 'GameInstallation') -> tuple[TransformStep, ...]:
        """Gera os arquivos necessários para este profile.
        
        Para operações 'replace': gera swap_*.bin (substituição completa)
        Para operações 'swap_stereo'/'invert'/'unreliable': gera transform_mode.txt
        (transformação em runtime)
        
        Returns:
            Tuple de TransformStep
        """
        from fnaf_mod.game_detector.detector import GameInstallation
        
        root = installation.root.resolve()
        steps: list[TransformStep] = []
        
        # Separa operações por tipo
        replace_ops = []  # Operações que geram swap_*.bin
        transform_ops = []  # Operações que geram transform_mode.txt

        for operation in self.profile.operations:
            if operation.transform == "replace":
                replace_ops.append(operation)
            elif operation.transform in ("swap_stereo", "swap_stereo_channels", "invert", "unreliable"):
                if operation.transform == "unreliable" and operation.params:
                    raise TransformationError(
                        "operação 'unreliable' não aceita parâmetros; "
                        "a cadeia de efeitos é fixa na implementação (params devem ser vazios)"
                    )
                transform_ops.append(operation)
            else:
                raise TransformationError(
                    f"transformação não suportada: {operation.transform}"
                )
        
        # Processa operações de substituição (replace)
        operations_by_buffer: dict[int, list] = {}
        for operation in replace_ops:
            operations_by_buffer.setdefault(operation.buffer_size, []).append(operation)
        
        for buffer_size, operations in operations_by_buffer.items():
            # Para cada buffer, aplica as operações em cadeia
            with tempfile.TemporaryDirectory(prefix=f"fnaf-swap-{buffer_size}-") as tmp:
                workspace = Path(tmp)
                
                # Pega o primeiro WAV como fonte
                first_op = operations[0]
                if "asset" not in first_op.params:
                    raise TransformationError(
                        f"Operação 'replace' para buffer {buffer_size} exige parâmetro 'asset'"
                    )
                
                asset_path = self._resolve_asset(first_op.params["asset"])
                current = workspace / "input.wav"
                shutil.copyfile(asset_path, current)
                
                # Aplica as operações subsequentes (se houver)
                for i, operation in enumerate(operations[1:], 1):
                    next_file = workspace / f"step_{i}.wav"
                    self._apply_operation(operation, current, next_file)
                    current = next_file
                
                # Gera o swap_*.bin
                swap_data = wav_to_swap_bin(current, buffer_size)
                steps.append(TransformStep(
                    path=f"swap_{buffer_size}.bin",
                    payload=swap_data
                ))
        
        # Processa operações de transformação (swap_stereo, invert, unreliable)
        if transform_ops:
            transformations = []
            for operation in transform_ops:
                mode = operation.transform
                # Normaliza nomes
                if mode == "swap_stereo_channels":
                    mode = "swap_stereo"
                transformations.append((operation.buffer_size, mode))
            
            # Gera o conteúdo do transform_mode.txt
            config_content = ""
            for buffer_size, mode in transformations:
                config_content += f"{buffer_size}:{mode}\n"
            
            steps.append(TransformStep(
                path="transform_mode.txt",
                payload=config_content.encode("utf-8")
            ))
        
        return tuple(steps)

    def _resolve_asset(self, raw: str) -> Path:
        """Resolve o asset de uma operação."""
        asset = Path(raw)
        candidates = (
            [asset] if asset.is_absolute() 
            else [self.asset_root / asset, Path.cwd() / asset]
        )
        for candidate in candidates:
            if candidate.is_file():
                return candidate.resolve()
        raise TransformationError(f"asset não encontrado: {raw}")

    def _apply_operation(
        self,
        operation,
        source: Path,
        destination: Path,
    ) -> None:
        """Aplica uma operação de transformação ao WAV (apenas para replace com operações adicionais)."""
        match operation.transform:
            case "swap_stereo_channels" | "swap_stereo":
                from fnaf_mod.audio import swap_stereo_channels
                swap_stereo_channels(source, destination)
            case "replace":
                if "asset" not in operation.params:
                    raise TransformationError(
                        f"operação 'replace' exige parâmetro 'asset'"
                    )
                asset = self._resolve_asset(operation.params["asset"])
                shutil.copyfile(asset, destination)
            case "gain":
                from fnaf_mod.audio import apply_gain
                if "factor" not in operation.params:
                    raise TransformationError(
                        f"operação 'gain' exige parâmetro 'factor'"
                    )
                apply_gain(source, destination, float(operation.params["factor"]))
            case _:
                raise TransformationError(
                    f"transformação não suportada para swap: {operation.transform}"
                )
