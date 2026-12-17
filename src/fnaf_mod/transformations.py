"""Registro das transformações embutidas na CLI."""

from __future__ import annotations

import json
from pathlib import Path

from fnaf_mod.apply import register_transformation
from fnaf_mod.errors import TransformationError
from fnaf_mod.mod.profile_transformation import ProfileTransformation
from fnaf_mod.profiles import load_profile
from fnaf_mod.swap_profiles import SwapProfile, load_swap_profile
from fnaf_mod.swap_transformation import SwapTransformation

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROFILES_DIR = PROJECT_ROOT / "profiles"


def _is_swap_profile(path: Path) -> bool:
    """Detecta se um profile é do tipo swap (usa buffer_size em vez de target)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if "operations" in data and len(data["operations"]) > 0:
            first_op = data["operations"][0]
            return "buffer_size" in first_op
    except (json.JSONDecodeError, KeyError, IndexError):
        pass
    return False


def load_transformations() -> tuple[ProfileTransformation | SwapTransformation, ...]:
    """Registra as transformações embutidas e devolve os perfis carregados."""
    if not PROFILES_DIR.is_dir():
        return ()

    loaded: list[ProfileTransformation | SwapTransformation] = []
    for path in sorted(PROFILES_DIR.glob("*.json")):
        try:
            if _is_swap_profile(path):
                # Profile de swap (gera swap_*.bin)
                profile = load_swap_profile(path)
                transformation = SwapTransformation(profile, PROJECT_ROOT)
            else:
                # Profile normal (modifica WAVs diretamente)
                profile = load_profile(path)
                transformation = ProfileTransformation(profile, PROJECT_ROOT)
        except (OSError, ValueError) as exc:
            raise TransformationError(f"não foi possível carregar o perfil {path}: {exc}") from exc
        register_transformation(transformation)
        loaded.append(transformation)
    return tuple(loaded)
