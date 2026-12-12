"""Testes da troca de canais de áudio."""

import struct
import wave
from collections.abc import Sequence
from pathlib import Path

import pytest

from fnaf_mod.audio import swap_stereo_channels

SAMPLE_RATE = 8000
SAMPLE_WIDTH = 2


def _write_stereo_wav(path: Path, frames: Sequence[tuple[int, int]]) -> None:
    """Gera um WAV PCM 16 bits estéreo determinístico."""
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(SAMPLE_WIDTH)
        writer.setframerate(SAMPLE_RATE)
        writer.writeframes(b"".join(struct.pack("<hh", left, right) for left, right in frames))


def _write_mono_wav(path: Path, samples: Sequence[int]) -> None:
    """Gera um WAV PCM 16 bits mono determinístico."""
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(SAMPLE_WIDTH)
        writer.setframerate(SAMPLE_RATE)
        writer.writeframes(b"".join(struct.pack("<h", sample) for sample in samples))


def _read_stereo_frames(path: Path) -> list[tuple[int, int]]:
    """Lê os frames de um WAV PCM 16 bits estéreo."""
    with wave.open(str(path), "rb") as reader:
        assert reader.getnchannels() == 2
        assert reader.getsampwidth() == SAMPLE_WIDTH
        data = reader.readframes(reader.getnframes())

    return list(struct.iter_unpack("<hh", data))


def test_swap_stereo_channels_swaps_left_and_right_samples(tmp_path: Path) -> None:
    source = tmp_path / "source.wav"
    destination = tmp_path / "destination.wav"
    original = [
        (0, 0),
        (1, -1),
        (1000, -2000),
        (32767, -32768),
        (-1234, 5678),
    ]
    _write_stereo_wav(source, original)

    frames = swap_stereo_channels(source, destination)

    expected = [(right, left) for left, right in original]
    assert frames == len(original)
    assert _read_stereo_frames(destination) == expected
    assert _read_stereo_frames(source) == original


def test_swap_stereo_channels_rejects_mono_wav(tmp_path: Path) -> None:
    source = tmp_path / "mono.wav"
    destination = tmp_path / "destination.wav"
    _write_mono_wav(source, [0, 1, -1])

    with pytest.raises(ValueError, match="estéreo"):
        swap_stereo_channels(source, destination)

    assert not destination.exists()


def test_swap_stereo_channels_raises_for_missing_source(tmp_path: Path) -> None:
    source = tmp_path / "missing.wav"
    destination = tmp_path / "destination.wav"

    with pytest.raises(FileNotFoundError, match="não encontrado"):
        swap_stereo_channels(source, destination)


def test_swap_stereo_channels_rejects_invalid_wav(tmp_path: Path) -> None:
    source = tmp_path / "invalid.wav"
    destination = tmp_path / "destination.wav"
    source.write_bytes(b"not a RIFF file")

    with pytest.raises(ValueError, match="WAV"):
        swap_stereo_channels(source, destination)


def test_swap_stereo_channels_rejects_same_source_and_destination(tmp_path: Path) -> None:
    source = tmp_path / "audio.wav"
    _write_stereo_wav(source, [(1, 2), (-3, 4)])

    with pytest.raises(ValueError, match="diferentes"):
        swap_stereo_channels(source, source)
