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
LEFT_TO_RIGHT_1 = "sounds/left to right 1.wav"
LEFT_TO_RIGHT_2 = "sounds/left to right 2.wav"
RIGHT_TO_LEFT_1 = "sounds/right to left 1.wav"
RIGHT_TO_LEFT_2 = "sounds/right to left 2.wav"
FOXY_RUN = "sounds/foxyrun1.wav"
RUN_AND_ENTER = "sounds/runandenter.wav"
BREATH = "sounds/breath.wav"
DOOR_CREAK = "sounds/doorcreak1.wav"
BREATHING = "sounds/breathing1.wav"
KITCHEN = "sounds/kitchen.wav"
FRED_LAUGH = "sounds/fredlaugh1.wav"
DISTANT_LAUGH = "sounds/distantlaugh.wav"
WALK = "sounds/walk1b.wav"
TITLE = "sounds/title.wav"
SCREAM_2 = "sounds/scream2.wav"
SCREAM_3 = "sounds/scream3.wav"
ALARM_CLOCK = "sounds/alarmclock4.wav"

ORIGINAL_FRAMES = {
    LEFT_TO_RIGHT_1: [1000, -1000, 2000, -2000, 3000, -3000],
    LEFT_TO_RIGHT_2: [1100, -1100, 2100, -2100],
    RIGHT_TO_LEFT_1: [1200, -1200, 2200, -2200],
    RIGHT_TO_LEFT_2: [1300, -1300, 2300, -2300],
    FOXY_RUN: [1400, -1400, 2400, -2400],
    RUN_AND_ENTER: [1500, -1500, 2500, -2500],
    BREATH: [1600, -1600, 2600, -2600],
    DOOR_CREAK: [1700, -1700, 2700, -2700],
    BREATHING: [100, -200, 300, -400, 500, -600],
    KITCHEN: [200, -300, 400, -500, 600, -700],
    FRED_LAUGH: [300, -400, 500, -600, 700, -800] * 100,
    DISTANT_LAUGH: [400, -500, 600, -700, 800, -900],
    WALK: [500, -600, 700, -800, 900, -1000],
    TITLE: [600, -700, 800, -900],
    SCREAM_2: [700, -800, 900, -1000],
    SCREAM_3: [800, -900, 1000, -1100],
    ALARM_CLOCK: [900, -1000, 1100, -1200],
}
STEREO_TARGETS = {
    LEFT_TO_RIGHT_1,
    LEFT_TO_RIGHT_2,
    RIGHT_TO_LEFT_1,
    RIGHT_TO_LEFT_2,
    FOXY_RUN,
    RUN_AND_ENTER,
    BREATH,
    DOOR_CREAK,
}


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
    sounds = root / "sounds"
    sounds.mkdir(parents=True)
    (root / PRIMARY).write_bytes(b"MZ")
    for target, frames in ORIGINAL_FRAMES.items():
        _write_wav(
            sounds / Path(target).name,
            frames,
            channels=2 if target in STEREO_TARGETS else 1,
        )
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
        (
            "unreliable-hearing",
            [BREATHING, BREATH, KITCHEN, FRED_LAUGH, DISTANT_LAUGH, WALK],
        ),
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


def test_meme_profile_creates_swap_bin(cli_runner: CliRunner, game_root: Path) -> None:
    """meme-nightmare is now a swap profile that creates swap_211680.bin."""
    applied = _invoke_apply(cli_runner, game_root, "--transformation", "meme-nightmare")

    assert applied.exit_code == 0, _combined(applied)
    # Swap profiles create swap_*.bin files instead of modifying WAV targets
    assert (game_root / "swap_211680.bin").is_file()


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
    assert BREATHING in result.stdout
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
                        "target": LEFT_TO_RIGHT_1,
                        "transform": "swap_stereo_channels",
                        "params": {},
                    },
                    {
                        "target": LEFT_TO_RIGHT_1,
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
    assert _read_frames(game_root / LEFT_TO_RIGHT_1) != ORIGINAL_FRAMES[LEFT_TO_RIGHT_1]


def test_profiles_text_output(cli_runner: CliRunner) -> None:
    result = cli_runner.invoke(app, ["profiles"])

    assert result.exit_code == 0, _combined(result)
    assert "meme-nightmare (v2) - 1 operação [swap]" in result.stdout
    assert "mirror-mode (v4) - 3 operações [swap]" in result.stdout
    assert "unreliable-hearing (v1) - 9 operações" in result.stdout
    assert "Substitui sons longos por zegotinha (via dsound.dll)." in result.stdout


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

    assert [operation.transform for operation in grouped[BREATHING]] == [
        "gain",
        "pitch_shift",
    ]
    assert [operation.transform for operation in grouped[WALK]] == [
        "time_stretch",
        "gain",
    ]


def test_missing_target_returns_exit_code_2(cli_runner: CliRunner, game_root: Path) -> None:
    (game_root / BREATHING).unlink()

    result = _invoke_apply(cli_runner, game_root, "--transformation", "unreliable-hearing")

    assert result.exit_code == 2
    assert "arquivo alvo não encontrado" in _combined(result)
    assert "Traceback" not in _combined(result)


def test_invalid_target_wav_returns_exit_code_2(
    cli_runner: CliRunner,
    game_root: Path,
) -> None:
    (game_root / BREATHING).write_bytes(b"not a wav")

    result = _invoke_apply(cli_runner, game_root, "--transformation", "unreliable-hearing")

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
    profile = load_profile(PROFILES_DIR / "unreliable-hearing.json")
    transformation = ProfileTransformation(profile, PROJECT_ROOT)
    (game_root / BREATHING).unlink()

    with pytest.raises(TransformationError, match="não encontrado"):
        transformation.plan(GameInstallation(root=game_root))


def test_mirror_mode_generates_transform_config(game_root: Path) -> None:
    """Mirror mode generates transform_mode.txt with all three buffer sizes."""
    from fnaf_mod.swap_profiles import load_swap_profile
    from fnaf_mod.swap_transformation import SwapTransformation

    profile = load_swap_profile(PROFILES_DIR / "mirror-mode.json")
    transformation = SwapTransformation(profile, PROJECT_ROOT)
    steps = transformation.plan(GameInstallation(root=game_root))

    # Should generate exactly one step: transform_mode.txt
    assert len(steps) == 1
    assert steps[0].path == "transform_mode.txt"

    content = steps[0].payload.decode("utf-8").strip()
    lines = content.split("\n")
    assert len(lines) == 3

    # Should contain all three buffer sizes with swap_stereo mode
    parsed = {line.split(":")[0]: line.split(":")[1] for line in lines}
    assert parsed == {
        "9600": "swap_stereo",
        "105840": "swap_stereo",
        "211680": "swap_stereo",
    }
