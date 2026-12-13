"""Registro das transformações embutidas na CLI."""

from __future__ import annotations

from pathlib import Path

from fnaf_mod.apply import register_transformation
from fnaf_mod.errors import TransformationError
from fnaf_mod.mod.profile_transformation import ProfileTransformation
from fnaf_mod.profiles import load_profile

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROFILES_DIR = PROJECT_ROOT / "profiles"


def load_transformations() -> tuple[ProfileTransformation, ...]:
    """Registra as transformações embutidas e devolve os perfis carregados."""
    if not PROFILES_DIR.is_dir():
        return ()

    loaded: list[ProfileTransformation] = []
    for path in sorted(PROFILES_DIR.glob("*.json")):
        try:
            profile = load_profile(path)
        except (OSError, ValueError) as exc:
            raise TransformationError(f"não foi possível carregar o perfil {path}: {exc}") from exc
        transformation = ProfileTransformation(profile, PROJECT_ROOT)
        register_transformation(transformation)
        loaded.append(transformation)
    return tuple(loaded)
