"""Geração de arquivo de configuração para transformações em runtime."""

from __future__ import annotations

from pathlib import Path


def create_transform_config(game_root: Path, transformations: list[tuple[int, str]]) -> Path:
    """Cria o arquivo transform_mode.txt para configurar transformações em runtime.
    
    Args:
        game_root: Diretório do jogo
        transformations: Lista de tuplas (buffer_size, mode)
            - buffer_size: 9600, 105840 ou 211680
            - mode: "swap_stereo", "invert", "unreliable", ou "none"
    
    Returns:
        Caminho para o transform_mode.txt criado
    """
    config_path = game_root / "transform_mode.txt"
    
    with open(config_path, "w", encoding="utf-8") as f:
        for buffer_size, mode in transformations:
            if mode != "none":
                f.write(f"{buffer_size}:{mode}\n")
    
    return config_path


def remove_transform_config(game_root: Path) -> bool:
    """Remove o arquivo transform_mode.txt.
    
    Returns:
        True se o arquivo foi removido, False se não existia
    """
    config_path = game_root / "transform_mode.txt"
    if config_path.exists():
        config_path.unlink()
        return True
    return False
