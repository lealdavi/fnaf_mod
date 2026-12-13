"""Testes de integração entre perfis, engine e CLI."""

from __future__ import annotations

import json
import sys
import wave
from array import array
from pathlib import Path

import pytest
from typer.testing import CliRunner

from fnaf_mod.cli.app import app
from fnaf_mod.errors import TransformationError
from fnaf_mod.game_detector import GameInstallation
from fnaf_mod.mod import ProfileTransformation
from fnaf_mod.profiles import load_profile

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROFILES_DIR = PROJECT_ROOT / "profiles"
PRIMARY = "FiveNightsatFreddys4.exe"
FOOTSTEPS = "audio/footsteps_left.wav"
BREATHING = "audio/breathing.wav"
DOOR_CREAK = "audio/door_creak.wav"
AMBIENCE = "audio/ambience.wav"

ORIGINAL_FRAMES = {
    FOOTSTEPS: [1000, -1000, 2000, -2000, 3000, -3000],
    BREATHING: [100, -200, 300, -400, 500, -600],
    DOOR_CREAK: [700, -700, 900, -900],
    AMBIENCE: [250, -250, 350, -350],
}
CHANNELS = {FOOTSTEPS: 2}


def _write_wav(path: Path, frames: list[int], *, channels: int = 1, rate: int = 8000) -> None:
    """Grava amostras PCM de 16 bits em ``path``."""
    samples = array("h", frames)
    if sys.byteorder != "little":
        samples.byteswap()
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(samples.tobytes())


def _read_frames(path: Path) -> list[int]:
    """Lê as amostras PCM de um WAV gerado pelos testes."""
    with wave.open(str(path), "rb") as reader:
        raw = reader.readframes(reader.getnframes())
    samples = array("h")
    samples.frombytes(raw)
    if sys.byteorder != "little":
        samples.byteswap()
    return samples.tolist()


def _combined(result: object) -> str:
    output = getattr(result, "output", "")
    stderr = getattr(result, "stderr", "")
    return f"{output}{stderr}"


@pytest.fixture
def game_root(tmp_path: Path) -> Path:
    """Cria uma instalação falsa de FNAF 4 com WAVs reais."""
    root = tmp_path / "game"
    audio = root / "audio"
    audio.mkdir(parents=True)
    (root / PRIMARY).write_bytes(b"MZ")
    for target, frames in ORIGINAL_FRAMES.items():
        _write_wav(audio / Path(target).name, frames, channels=CHANNELS.get(target, 1))
    return root


def _invoke_apply(
    cli_runner: CliRunner,
    root: Path,
    *arguments: str,
) -> object:
    return cli_runner.invoke(
        app,
        ["apply", "--root", str(root), "--yes", *arguments],
    )


@pytest.mark.parametrize(
    ("profile_name", "targets"),
    [
        ("mirror-mode", [FOOTSTEPS]),
        ("unreliable-hearing", [FOOTSTEPS, BREATHING, DOOR_CREAK, AMBIENCE]),
        ("meme-nightmare", [FOOTSTEPS, BREATHING, DOOR_CREAK]),
    ],
)
def test_apply_and_restore_profile(
    cli_runner: CliRunner,
    game_root: Path,
    profile_name: str,
    targets: list[str],
) -> None:
    originals = {target: (game_root / target).read_bytes() for target in targets}

    applied = _invoke_apply(cli_runner, game_root, "--transformation", profile_name)

    assert applied.exit_code == 0, _combined(applied)
    for target in targets:
        assert (game_root / target).read_bytes() != originals[target]

    verified = cli_runner.invoke(app, ["verify", "--root", str(game_root)])
    assert verified.exit_code == 0, _combined(verified)

    restored = cli_runner.invoke(app, ["restore", "--root", str(game_root), "--yes"])

    assert restored.exit_code == 0, _combined(restored)
    for target in targets:
        assert (game_root / target).read_bytes() == originals[target]


def test_mirror_profile_swaps_stereo_channels(cli_runner: CliRunner, game_root: Path) -> None:
    applied = _invoke_apply(cli_runner, game_root, "--transformation", "mirror-mode")

    assert applied.exit_code == 0, _combined(applied)
    assert _read_frames(game_root / FOOTSTEPS) == [-1000, 1000, -2000, 2000, -3000, 3000]


def test_meme_profile_replaces_with_asset_bytes(cli_runner: CliRunner, game_root: Path) -> None:
    applied = _invoke_apply(cli_runner, game_root, "--transformation", "meme-nightmare")

    assert applied.exit_code == 0, _combined(applied)
    asset = PROJECT_ROOT / "assets" / "meme" / "airhorn_synth.wav"
    assert (game_root / FOOTSTEPS).read_bytes() == asset.read_bytes()


def test_dry_run_lists_targets_and_operations(cli_runner: CliRunner, game_root: Path) -> None:
    result = cli_runner.invoke(
        app,
        [
            "apply",
            "--root",
            str(game_root),
            "--transformation",
            "unreliable-hearing",
            "--dry-run",
        ],
    )

    assert result.exit_code == 0, _combined(result)
    assert FOOTSTEPS in result.stdout
    assert "gain(factor=0.92) -> pitch_shift(semitones=-0.35)" in result.stdout
    assert not (game_root / ".fnaf-mod-backup").exists()


def test_external_profile_uses_its_directory_for_assets(
    cli_runner: CliRunner,
    game_root: Path,
    tmp_path: Path,
) -> None:
    external = tmp_path / "external"
    external.mkdir()
    replacement = external / "beep.wav"
    _write_wav(replacement, [11, -22, 33, -44])
    profile_path = external / "external.json"
    profile_path.write_text(
        json.dumps(
            {
                "name": "external-replace",
                "version": 1,
                "seed": 7,
                "description": "Perfil externo de teste.",
                "operations": [
                    {
                        "target": BREATHING,
                        "transform": "replace",
                        "params": {"asset": "beep.wav"},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    result = _invoke_apply(cli_runner, game_root, "--profile", str(profile_path))

    assert result.exit_code == 0, _combined(result)
    assert (game_root / BREATHING).read_bytes() == replacement.read_bytes()


def test_normalize_and_echo_defaults_are_applied(
    cli_runner: CliRunner,
    game_root: Path,
    tmp_path: Path,
) -> None:
    profile_path = tmp_path / "defaults.json"
    profile_path.write_text(
        json.dumps(
            {
                "name": "defaults",
                "version": 1,
                "seed": 7,
                "description": "Exercita parâmetros padrão.",
                "operations": [
                    {"target": BREATHING, "transform": "normalize", "params": {}},
                    {
                        "target": BREATHING,
                        "transform": "echo",
                        "params": {"delay_ms": 10.0},
                    },
                    {
                        "target": FOOTSTEPS,
                        "transform": "swap_stereo_channels",
                        "params": {},
                    },
                    {
                        "target": FOOTSTEPS,
                        "transform": "time_stretch",
                        "params": {"rate": 1.5},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    result = _invoke_apply(cli_runner, game_root, "--profile", str(profile_path))

    assert result.exit_code == 0, _combined(result)
    assert (game_root / BREATHING).read_bytes()
    assert _read_frames(game_root / FOOTSTEPS) != ORIGINAL_FRAMES[FOOTSTEPS]


def test_profiles_text_output(cli_runner: CliRunner) -> None:
    result = cli_runner.invoke(app, ["profiles"])

    assert result.exit_code == 0, _combined(result)
    assert "meme-nightmare (v1) - 3 operações" in result.stdout
    assert "mirror-mode (v1) - 1 operação" in result.stdout
    assert "unreliable-hearing (v1) - 9 operações" in result.stdout
    assert "Substitui sons do jogo por efeitos cômicos sintetizados." in result.stdout


def test_profiles_json_output(cli_runner: CliRunner) -> None:
    result = cli_runner.invoke(app, ["profiles", "--json"])

    assert result.exit_code == 0, _combined(result)
    payload = json.loads(result.stdout)
    by_name = {item["name"]: item for item in payload}
    assert set(by_name) == {"meme-nightmare", "mirror-mode", "unreliable-hearing"}
    assert by_name["unreliable-hearing"]["version"] == 1
    assert by_name["unreliable-hearing"]["operations"] == 9
    assert by_name["mirror-mode"]["description"]


def test_profile_transformation_groups_chained_operations() -> None:
    profile = load_profile(PROFILES_DIR / "unreliable-hearing.json")
    transformation = ProfileTransformation(profile, PROJECT_ROOT)

    grouped = dict(transformation.grouped_operations())

    assert [operation.transform for operation in grouped[FOOTSTEPS]] == [
        "gain",
        "pitch_shift",
    ]
    assert [operation.transform for operation in grouped[AMBIENCE]] == [
        "time_stretch",
        "echo",
        "gain",
    ]


def test_missing_target_returns_exit_code_2(cli_runner: CliRunner, game_root: Path) -> None:
    (game_root / FOOTSTEPS).unlink()

    result = _invoke_apply(cli_runner, game_root, "--transformation", "mirror-mode")

    assert result.exit_code == 2
    assert "arquivo alvo não encontrado" in _combined(result)
    assert "Traceback" not in _combined(result)


def test_invalid_target_wav_returns_exit_code_2(
    cli_runner: CliRunner,
    game_root: Path,
) -> None:
    (game_root / FOOTSTEPS).write_bytes(b"not a wav")

    result = _invoke_apply(cli_runner, game_root, "--transformation", "mirror-mode")

    assert result.exit_code == 2
    assert "WAV" in _combined(result)
    assert "Traceback" not in _combined(result)


def test_missing_replacement_asset_returns_exit_code_2(
    cli_runner: CliRunner,
    game_root: Path,
    tmp_path: Path,
) -> None:
    profile_path = tmp_path / "missing-asset.json"
    profile_path.write_text(
        json.dumps(
            {
                "name": "missing-asset",
                "version": 1,
                "seed": 7,
                "description": "Asset ausente.",
                "operations": [
                    {
                        "target": BREATHING,
                        "transform": "replace",
                        "params": {"asset": "missing.wav"},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    result = _invoke_apply(cli_runner, game_root, "--profile", str(profile_path))

    assert result.exit_code == 2
    assert "asset de substituição não encontrado" in _combined(result)


def test_invalid_external_profile_returns_exit_code_2(
    cli_runner: CliRunner,
    game_root: Path,
    tmp_path: Path,
) -> None:
    profile_path = tmp_path / "invalid.json"
    profile_path.write_text("{invalid", encoding="utf-8")

    result = _invoke_apply(cli_runner, game_root, "--profile", str(profile_path))

    assert result.exit_code == 2
    assert "não foi possível carregar o perfil" in _combined(result)


def test_missing_required_transform_parameter_returns_exit_code_2(
    cli_runner: CliRunner,
    game_root: Path,
    tmp_path: Path,
) -> None:
    profile_path = tmp_path / "missing-param.json"
    profile_path.write_text(
        json.dumps(
            {
                "name": "missing-param",
                "version": 1,
                "seed": 7,
                "description": "Parâmetro obrigatório ausente.",
                "operations": [
                    {"target": BREATHING, "transform": "gain", "params": {}},
                ],
            }
        ),
        encoding="utf-8",
    )

    result = _invoke_apply(cli_runner, game_root, "--profile", str(profile_path))

    assert result.exit_code == 2
    assert "parâmetro obrigatório ausente" in _combined(result)


def test_profile_plan_raises_for_missing_target(game_root: Path) -> None:
    profile = load_profile(PROFILES_DIR / "mirror-mode.json")
    transformation = ProfileTransformation(profile, PROJECT_ROOT)
    (game_root / FOOTSTEPS).unlink()

    with pytest.raises(TransformationError, match="não encontrado"):
        transformation.plan(GameInstallation(root=game_root))
