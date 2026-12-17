"""Testes dos modelos e do carregamento de perfis."""

import json
import wave
from pathlib import Path

import pytest
from pydantic import ValidationError

from fnaf_mod.profiles import ModProfile, load_profile
from fnaf_mod.swap_profiles import SwapProfile, load_swap_profile

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MIRROR_PROFILE = PROJECT_ROOT / "profiles" / "mirror-mode.json"
UNRELIABLE_HEARING_PROFILE = PROJECT_ROOT / "profiles" / "unreliable-hearing.json"
MEME_NIGHTMARE_PROFILE = PROJECT_ROOT / "profiles" / "meme-nightmare.json"
MEME_ASSETS = (
    PROJECT_ROOT / "assets" / "meme" / "airhorn_synth.wav",
    PROJECT_ROOT / "assets" / "meme" / "sad_trombone_synth.wav",
    PROJECT_ROOT / "assets" / "meme" / "bonk_synth.wav",
)


def _valid_operation() -> dict[str, object]:
    """Retorna uma operação válida para os testes."""
    return {
        "target": "audio/test.wav",
        "transform": "swap_stereo_channels",
        "params": {},
    }


def _valid_profile_data() -> dict[str, object]:
    """Retorna um perfil válido para os testes."""
    return {
        "name": "test-profile",
        "version": 1,
        "seed": 42,
        "description": "Perfil de teste.",
        "operations": [_valid_operation()],
    }


def test_load_mirror_mode_profile() -> None:
    profile = load_swap_profile(MIRROR_PROFILE)

    assert profile.name == "mirror-mode"
    assert profile.version == 4
    assert profile.seed == 2026
    assert profile.description
    assert len(profile.operations) == 3

    assert {operation.buffer_size for operation in profile.operations} == {
        9600,
        105840,
        211680,
    }
    assert all(operation.transform == "swap_stereo" for operation in profile.operations)
    assert all(operation.params == {} for operation in profile.operations)


@pytest.mark.parametrize(
    ("path", "name"),
    [
        (UNRELIABLE_HEARING_PROFILE, "unreliable-hearing"),
    ],
)
def test_load_unreliable_hearing_swap_profile(path: Path, name: str) -> None:
    profile = load_swap_profile(path)

    assert profile.name == name
    assert profile.version == 2
    assert profile.seed == 2026
    assert len(profile.operations) == 3
    assert {operation.buffer_size for operation in profile.operations} == {
        9600,
        105840,
        211680,
    }
    assert all(operation.transform == "unreliable" for operation in profile.operations)
    assert all(operation.params == {} for operation in profile.operations)


def test_load_meme_nightmare_swap_profile() -> None:
    profile = load_swap_profile(MEME_NIGHTMARE_PROFILE)

    assert profile.name == "meme-nightmare"
    assert profile.version == 2
    assert profile.seed == 2026
    assert profile.operations


def _replace_asset_paths(profile: ModProfile) -> list[Path]:
    """Resolve os caminhos dos assets referenciados por operações ``replace``."""
    paths: list[Path] = []
    for operation in profile.operations:
        if operation.transform != "replace":
            continue
        asset = operation.params.get("asset")
        assert isinstance(asset, str)
        asset_path = Path(asset)
        paths.append(asset_path if asset_path.is_absolute() else PROJECT_ROOT / asset_path)
    return paths


def _replace_swap_asset_paths(profile: 'SwapProfile') -> list[Path]:
    """Resolve os caminhos dos assets referenciados por operações ``replace`` em um SwapProfile."""
    paths: list[Path] = []
    for operation in profile.operations:
        if operation.transform != "replace":
            continue
        asset = operation.params.get("asset")
        if not isinstance(asset, str):
            continue
        asset_path = Path(asset)
        paths.append(asset_path if asset_path.is_absolute() else PROJECT_ROOT / asset_path)
    return paths


def test_meme_replace_assets_are_valid_pcm_wavs() -> None:
    profile = load_swap_profile(MEME_NIGHTMARE_PROFILE)
    assets = _replace_swap_asset_paths(profile)

    assert len(set(assets)) >= 1  # At least one asset

    for asset in assets:
        assert asset.is_file()
        with wave.open(str(asset), "rb") as reader:
            assert reader.getcomptype() == "NONE"
            assert reader.getsampwidth() == 2
            assert reader.getnchannels() in (1, 2)
            assert reader.getnframes() > 0
            assert reader.readframes(reader.getnframes())


def test_rejects_invalid_transform() -> None:
    data = _valid_profile_data()
    data["operations"] = [{"target": "audio/test.wav", "transform": "invalid", "params": {}}]

    with pytest.raises(ValidationError):
        ModProfile.model_validate(data)


def test_rejects_missing_required_field() -> None:
    data = _valid_profile_data()
    data.pop("name")

    with pytest.raises(ValidationError):
        ModProfile.model_validate(data)


def test_rejects_extra_top_level_field() -> None:
    data = _valid_profile_data()
    data["unknown"] = True

    with pytest.raises(ValidationError):
        ModProfile.model_validate(data)


def test_rejects_extra_operation_field() -> None:
    data = _valid_profile_data()
    data["operations"] = [
        {
            "target": "audio/test.wav",
            "transform": "swap_stereo_channels",
            "params": {},
            "unknown": True,
        }
    ]

    with pytest.raises(ValidationError):
        ModProfile.model_validate(data)


@pytest.mark.parametrize(
    "target",
    [
        "../secret.wav",
        "/abs/path.wav",
        "C:/windows.wav",
        "audio\\test.wav",
    ],
)
def test_rejects_invalid_target(target: str) -> None:
    data = _valid_profile_data()
    data["operations"] = [{"target": target, "transform": "swap_stereo_channels", "params": {}}]

    with pytest.raises(ValidationError):
        ModProfile.model_validate(data)


def test_load_profile_raises_for_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_profile(tmp_path / "missing.json")


def test_load_profile_rejects_invalid_json(tmp_path: Path) -> None:
    path = tmp_path / "invalid.json"
    path.write_text("{invalid", encoding="utf-8")

    with pytest.raises(ValueError, match="JSON"):
        load_profile(path)


def test_load_profile_wraps_schema_errors(tmp_path: Path) -> None:
    data = _valid_profile_data()
    data["version"] = 0
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError, match="perfil"):
        load_profile(path)


def test_rejects_empty_operations() -> None:
    data = _valid_profile_data()
    data["operations"] = []

    with pytest.raises(ValidationError):
        ModProfile.model_validate(data)
