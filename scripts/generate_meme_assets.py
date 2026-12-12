#!/usr/bin/env python3
"""Gera efeitos sonoros cômicos determinísticos em WAV PCM de 16 bits."""

import math
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 44100
SAMPLE_WIDTH = 2
MAX_SAMPLE = 32767
MIN_SAMPLE = -32768
OUTPUT_DIR = Path(__file__).resolve().parents[1] / "assets" / "meme"


def _clamp_sample(value: float) -> int:
    """Converte uma amostra em ponto flutuante para inteiro de 16 bits."""
    return max(MIN_SAMPLE, min(MAX_SAMPLE, round(value)))


def _write_wav(path: Path, samples: list[float]) -> None:
    """Grava amostras normalizadas em ``path`` como WAV PCM mono de 16 bits."""
    frames = b"".join(struct.pack("<h", _clamp_sample(sample * MAX_SAMPLE)) for sample in samples)
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(SAMPLE_WIDTH)
        writer.setframerate(SAMPLE_RATE)
        writer.writeframes(frames)


def _normalize(samples: list[float], peak: float = 0.85) -> list[float]:
    """Escala as amostras para que o maior valor absoluto seja ``peak``."""
    maximum = max((abs(sample) for sample in samples), default=0.0)
    if maximum == 0.0:
        return samples
    scale = peak / maximum
    return [sample * scale for sample in samples]


def _envelope(time: float, duration: float, attack: float, release: float) -> float:
    """Aplica um envelope linear de ataque e liberação."""
    if time < attack:
        return time / attack
    if time > duration - release:
        return max(0.0, (duration - time) / release)
    return 1.0


def _synthesize_airhorn() -> list[float]:
    """Gera um acorde de metais curto e brilhante."""
    duration = 0.6
    frequencies = (466.16, 587.33, 698.46)
    samples: list[float] = []
    for index in range(round(duration * SAMPLE_RATE)):
        time = index / SAMPLE_RATE
        value = 0.0
        for frequency in frequencies:
            phase = 2.0 * math.pi * frequency * time
            value += math.sin(phase) + 0.45 * math.sin(2.0 * phase)
            value += 0.22 * math.sin(3.0 * phase)
        vibrato = 1.0 + 0.01 * math.sin(2.0 * math.pi * 5.5 * time)
        value *= vibrato * _envelope(time, duration, 0.015, 0.2) / len(frequencies)
        samples.append(value)
    return _normalize(samples, peak=0.8)


def _synthesize_sad_trombone() -> list[float]:
    """Gera quatro notas descendentes com deslizamento e vibrato."""
    notes = (392.0, 349.23, 311.13, 261.63)
    note_duration = 0.42
    samples: list[float] = []
    phase = 0.0
    for index in range(round(len(notes) * note_duration * SAMPLE_RATE)):
        time = index / SAMPLE_RATE
        note_index = min(int(time / note_duration), len(notes) - 1)
        local_time = time - note_index * note_duration
        previous = notes[note_index - 1] if note_index > 0 else notes[0] * 1.04
        start = previous * 0.98
        end = notes[note_index]
        glide = local_time / note_duration
        frequency = start + (end - start) * glide
        if note_index == len(notes) - 1:
            frequency *= 1.0 + 0.012 * math.sin(2.0 * math.pi * 6.0 * local_time)
        phase += 2.0 * math.pi * frequency / SAMPLE_RATE
        value = math.sin(phase) + 0.5 * math.sin(2.0 * phase)
        value += 0.33 * math.sin(3.0 * phase)
        envelope = _envelope(local_time, note_duration, 0.02, 0.08)
        samples.append(value * envelope / 1.83)
    return _normalize(samples, peak=0.82)


def _synthesize_bonk() -> list[float]:
    """Gera um baque curto com queda exponencial de tom."""
    duration = 0.22
    samples: list[float] = []
    phase = 0.0
    for index in range(round(duration * SAMPLE_RATE)):
        time = index / SAMPLE_RATE
        frequency = 55.0 + 135.0 * math.exp(-18.0 * time)
        phase += 2.0 * math.pi * frequency / SAMPLE_RATE
        value = math.sin(phase) * math.exp(-16.0 * time)
        value += 0.2 * math.sin(2.0 * phase) * math.exp(-30.0 * time)
        samples.append(value * _envelope(time, duration, 0.003, 0.02))
    return _normalize(samples, peak=0.9)


def main() -> int:
    """Gera todos os efeitos e retorna zero em caso de sucesso."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    assets = {
        "airhorn_synth.wav": _synthesize_airhorn(),
        "sad_trombone_synth.wav": _synthesize_sad_trombone(),
        "bonk_synth.wav": _synthesize_bonk(),
    }
    for filename, samples in assets.items():
        path = OUTPUT_DIR / filename
        _write_wav(path, samples)
        print(f"OK: {len(samples)} amostras gravadas em {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
