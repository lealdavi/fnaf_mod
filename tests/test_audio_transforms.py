"""Testes das transformações determinísticas de áudio."""

import math
import struct
import wave
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from fnaf_mod.audio import (
    apply_echo,
    apply_gain,
    normalize_audio,
    pitch_shift,
    time_stretch,
)

SAMPLE_RATE = 8000
SAMPLE_WIDTH = 2


def _sine_wave(frame_count: int, frequency: float, amplitude: int = 10000) -> list[int]:
    """Gera uma senoide PCM de 16 bits determinística."""
    return [
        round(amplitude * math.sin(2.0 * math.pi * frequency * index / SAMPLE_RATE))
        for index in range(frame_count)
    ]


def _write_mono_wav(path: Path, samples: Sequence[int]) -> None:
    """Gera um WAV PCM 16 bits mono determinístico."""
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(SAMPLE_WIDTH)
        writer.setframerate(SAMPLE_RATE)
        writer.writeframes(b"".join(struct.pack("<h", sample) for sample in samples))


def _write_stereo_wav(path: Path, frames: Sequence[tuple[int, int]]) -> None:
    """Gera um WAV PCM 16 bits estéreo determinístico."""
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(SAMPLE_WIDTH)
        writer.setframerate(SAMPLE_RATE)
        writer.writeframes(b"".join(struct.pack("<hh", left, right) for left, right in frames))


def _write_8bit_mono_wav(path: Path, samples: Sequence[int]) -> None:
    """Gera um WAV PCM de 8 bits para testar larguras não suportadas."""
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(1)
        writer.setframerate(SAMPLE_RATE)
        writer.writeframes(bytes(samples))


def _write_three_channel_wav(path: Path, frames: Sequence[tuple[int, int, int]]) -> None:
    """Gera um WAV PCM de 16 bits com três canais."""
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(3)
        writer.setsampwidth(SAMPLE_WIDTH)
        writer.setframerate(SAMPLE_RATE)
        writer.writeframes(b"".join(struct.pack("<hhh", *frame) for frame in frames))


def _read_mono(path: Path) -> list[int]:
    """Lê as amostras de um WAV PCM 16 bits mono."""
    with wave.open(str(path), "rb") as reader:
        assert reader.getnchannels() == 1
        assert reader.getsampwidth() == SAMPLE_WIDTH
        data = reader.readframes(reader.getnframes())

    return [sample for (sample,) in struct.iter_unpack("<h", data)]


def _read_stereo(path: Path) -> list[tuple[int, int]]:
    """Lê os frames de um WAV PCM 16 bits estéreo."""
    with wave.open(str(path), "rb") as reader:
        assert reader.getnchannels() == 2
        assert reader.getsampwidth() == SAMPLE_WIDTH
        data = reader.readframes(reader.getnframes())

    return list(struct.iter_unpack("<hh", data))


def _wav_params(path: Path) -> tuple[int, int, int, int]:
    """Retorna canais, largura, taxa de amostragem e frames de um WAV."""
    with wave.open(str(path), "rb") as reader:
        return (
            reader.getnchannels(),
            reader.getsampwidth(),
            reader.getframerate(),
            reader.getnframes(),
        )


def _count_zero_crossings(samples: Sequence[int]) -> int:
    """Conta trocas de sinal entre amostras consecutivas."""
    return sum(
        1 for index in range(1, len(samples)) if (samples[index - 1] < 0) != (samples[index] < 0)
    )


@pytest.fixture
def mono_sine(tmp_path: Path) -> Path:
    """Cria uma senoide mono de 440 Hz com um segundo de duração."""
    path = tmp_path / "mono_sine.wav"
    _write_mono_wav(path, _sine_wave(8000, 440.0))
    return path


@pytest.fixture
def stereo_sine(tmp_path: Path) -> Path:
    """Cria uma senoide estéreo determinística."""
    path = tmp_path / "stereo_sine.wav"
    left = _sine_wave(800, 440.0, amplitude=8000)
    right = _sine_wave(800, 660.0, amplitude=4000)
    _write_stereo_wav(path, list(zip(left, right, strict=True)))
    return path


@pytest.fixture
def impulse_mono(tmp_path: Path) -> Path:
    """Cria um impulso mono seguido de silêncio."""
    path = tmp_path / "impulse.wav"
    samples = [0] * 800
    samples[0] = 10000
    _write_mono_wav(path, samples)
    return path


def test_apply_gain_scales_samples(mono_sine: Path, tmp_path: Path) -> None:
    destination = tmp_path / "gain.wav"
    original = _read_mono(mono_sine)

    frames = apply_gain(mono_sine, destination, 2.0)

    assert frames == len(original)
    assert _read_mono(destination) == [sample * 2 for sample in original]
    assert _read_mono(mono_sine) == original


def test_apply_gain_clamps_without_overflow(tmp_path: Path) -> None:
    source = tmp_path / "clamp.wav"
    destination = tmp_path / "clamped.wav"
    _write_mono_wav(source, [32767, -32768, 20000, -20000, 0])

    frames = apply_gain(source, destination, 3.0)

    assert frames == 5
    assert _read_mono(destination) == [32767, -32768, 32767, -32768, 0]


def test_apply_gain_zero_silences_audio(mono_sine: Path, tmp_path: Path) -> None:
    destination = tmp_path / "silenced.wav"

    frames = apply_gain(mono_sine, destination, 0.0)

    assert frames == 8000
    assert set(_read_mono(destination)) == {0}


def test_normalize_audio_scales_peak(mono_sine: Path, tmp_path: Path) -> None:
    destination = tmp_path / "normalized.wav"

    frames = normalize_audio(mono_sine, destination, target_peak=0.95)

    processed = _read_mono(destination)
    assert frames == len(processed) == 8000
    assert max(abs(sample) for sample in processed) == pytest.approx(0.95 * 32767, abs=1)


def test_normalize_audio_preserves_silence(tmp_path: Path) -> None:
    source = tmp_path / "silent.wav"
    destination = tmp_path / "normalized.wav"
    _write_mono_wav(source, [0] * 800)

    frames = normalize_audio(source, destination)

    assert frames == 800
    assert set(_read_mono(destination)) == {0}


def test_apply_echo_adds_delayed_copy(impulse_mono: Path, tmp_path: Path) -> None:
    destination = tmp_path / "echo.wav"
    source = _read_mono(impulse_mono)

    frames = apply_echo(impulse_mono, destination, delay_ms=10.0, decay=0.5)

    processed = _read_mono(destination)
    expected_delay = 80
    assert frames == len(source) + expected_delay
    assert len(processed) == frames
    assert processed[0] == 10000
    assert processed[expected_delay] == 5000
    assert set(processed[1:expected_delay]) == {0}
    assert set(processed[expected_delay + 1 :]) == {0}


def test_apply_echo_clamps_combined_samples(tmp_path: Path) -> None:
    source = tmp_path / "loud.wav"
    destination = tmp_path / "loud_echo.wav"
    _write_mono_wav(source, [30000, 30000, 0])

    frames = apply_echo(source, destination, delay_ms=0.125, decay=1.0)

    assert frames == 4
    assert _read_mono(destination) == [30000, 32767, 30000, 0]


def test_apply_echo_preserves_stereo_channels(tmp_path: Path) -> None:
    source = tmp_path / "stereo_impulse.wav"
    destination = tmp_path / "stereo_echo.wav"
    frames = [(10000, 0)] + [(0, 0)] * 799
    _write_stereo_wav(source, frames)

    written = apply_echo(source, destination, delay_ms=10.0, decay=0.5)

    processed = _read_stereo(destination)
    assert written == 880
    assert len(processed) == 880
    assert processed[0] == (10000, 0)
    assert processed[80] == (5000, 0)
    assert processed[1:80] == [(0, 0)] * 79
    assert processed[81:] == [(0, 0)] * 799


@pytest.mark.parametrize(("rate", "expected_frames"), [(2.0, 4000), (0.5, 16000)])
def test_time_stretch_scales_frame_count(
    mono_sine: Path,
    tmp_path: Path,
    rate: float,
    expected_frames: int,
) -> None:
    destination = tmp_path / f"stretched_{rate}.wav"

    frames = time_stretch(mono_sine, destination, rate)

    assert frames == expected_frames
    assert _wav_params(destination) == (1, SAMPLE_WIDTH, SAMPLE_RATE, expected_frames)


def test_time_stretch_preserves_stereo(stereo_sine: Path, tmp_path: Path) -> None:
    destination = tmp_path / "stretched_stereo.wav"

    frames = time_stretch(stereo_sine, destination, 2.0)

    assert frames == 400
    assert _wav_params(destination) == (2, SAMPLE_WIDTH, SAMPLE_RATE, 400)


def test_pitch_shift_up_increases_frequency_without_changing_length(
    mono_sine: Path,
    tmp_path: Path,
) -> None:
    destination = tmp_path / "pitch_up.wav"
    original = _read_mono(mono_sine)

    frames = pitch_shift(mono_sine, destination, 12.0)

    shifted = _read_mono(destination)
    original_crossings = _count_zero_crossings(original)
    shifted_crossings = _count_zero_crossings(shifted)
    assert frames == len(shifted) == len(original) == 8000
    assert _wav_params(destination) == (1, SAMPLE_WIDTH, SAMPLE_RATE, 8000)
    assert shifted_crossings > original_crossings * 1.8
    assert shifted_crossings < original_crossings * 2.2


def test_pitch_shift_down_lowers_frequency(mono_sine: Path, tmp_path: Path) -> None:
    destination = tmp_path / "pitch_down.wav"
    original = _read_mono(mono_sine)

    frames = pitch_shift(mono_sine, destination, -12.0)

    shifted = _read_mono(destination)
    assert frames == len(shifted) == len(original)
    assert _count_zero_crossings(shifted) < _count_zero_crossings(original) * 0.6


def test_pitch_shift_zero_semitones_preserves_samples(mono_sine: Path, tmp_path: Path) -> None:
    destination = tmp_path / "pitch_same.wav"

    frames = pitch_shift(mono_sine, destination, 0.0)

    assert frames == 8000
    assert _read_mono(destination) == _read_mono(mono_sine)


def test_apply_gain_rejects_negative_factor(mono_sine: Path, tmp_path: Path) -> None:
    destination = tmp_path / "invalid.wav"

    with pytest.raises(ValueError, match="factor"):
        apply_gain(mono_sine, destination, -0.1)

    assert not destination.exists()


@pytest.mark.parametrize("rate", [0.0, -1.0])
def test_time_stretch_rejects_non_positive_rate(
    mono_sine: Path,
    tmp_path: Path,
    rate: float,
) -> None:
    with pytest.raises(ValueError, match="rate"):
        time_stretch(mono_sine, tmp_path / "invalid.wav", rate)


@pytest.mark.parametrize("target_peak", [0.0, -0.5, 1.1])
def test_normalize_audio_rejects_invalid_target_peak(
    mono_sine: Path,
    tmp_path: Path,
    target_peak: float,
) -> None:
    with pytest.raises(ValueError, match="target_peak"):
        normalize_audio(mono_sine, tmp_path / "invalid.wav", target_peak)


@pytest.mark.parametrize(
    ("delay_ms", "decay"),
    [(0.0, 0.5), (-1.0, 0.5), (180.0, -0.1), (180.0, 1.1)],
)
def test_apply_echo_rejects_invalid_parameters(
    mono_sine: Path,
    tmp_path: Path,
    delay_ms: float,
    decay: float,
) -> None:
    with pytest.raises(ValueError, match="delay_ms|decay"):
        apply_echo(mono_sine, tmp_path / "invalid.wav", delay_ms=delay_ms, decay=decay)


@pytest.mark.parametrize("semitones", [math.nan, math.inf, -math.inf])
def test_pitch_shift_rejects_non_finite_semitones(
    mono_sine: Path,
    tmp_path: Path,
    semitones: float,
) -> None:
    with pytest.raises(ValueError, match="semitones"):
        pitch_shift(mono_sine, tmp_path / "invalid.wav", semitones)


@pytest.mark.parametrize(
    "transform",
    [
        lambda source, destination: apply_gain(source, destination, 1.0),
        lambda source, destination: normalize_audio(source, destination),
        lambda source, destination: apply_echo(source, destination),
        lambda source, destination: time_stretch(source, destination, 2.0),
        lambda source, destination: pitch_shift(source, destination, 12.0),
    ],
)
def test_transforms_raise_for_missing_source(
    tmp_path: Path,
    transform: Callable[[Path, Path], int],
) -> None:
    source = tmp_path / "missing.wav"

    with pytest.raises(FileNotFoundError, match="não encontrado"):
        transform(source, tmp_path / "destination.wav")


@pytest.mark.parametrize(
    "transform",
    [
        lambda source, destination: apply_gain(source, destination, 1.0),
        lambda source, destination: normalize_audio(source, destination),
        lambda source, destination: apply_echo(source, destination),
        lambda source, destination: time_stretch(source, destination, 2.0),
        lambda source, destination: pitch_shift(source, destination, 12.0),
    ],
)
def test_transforms_reject_same_source_and_destination(
    mono_sine: Path,
    transform: Callable[[Path, Path], int],
) -> None:
    with pytest.raises(ValueError, match="diferentes"):
        transform(mono_sine, mono_sine)

    assert mono_sine.is_file()


def test_transforms_reject_invalid_wav(tmp_path: Path) -> None:
    source = tmp_path / "invalid.wav"
    destination = tmp_path / "destination.wav"
    source.write_bytes(b"not a RIFF file")

    with pytest.raises(ValueError, match="WAV"):
        apply_gain(source, destination, 1.0)

    assert not destination.exists()


def test_transforms_reject_unsupported_sample_width(tmp_path: Path) -> None:
    source = tmp_path / "8bit.wav"
    destination = tmp_path / "destination.wav"
    _write_8bit_mono_wav(source, [0, 1, 2])

    with pytest.raises(ValueError, match="16 bits"):
        time_stretch(source, destination, 2.0)

    assert not destination.exists()


def test_transforms_reject_unsupported_channel_count(tmp_path: Path) -> None:
    source = tmp_path / "three_channels.wav"
    destination = tmp_path / "destination.wav"
    _write_three_channel_wav(source, [(0, 0, 0), (1, 2, 3)])

    with pytest.raises(ValueError, match="mono ou estéreo"):
        normalize_audio(source, destination)

    assert not destination.exists()
