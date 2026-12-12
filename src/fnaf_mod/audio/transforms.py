"""Transformações determinísticas de áudio PCM WAV."""

import math
import sys
import wave
from array import array
from collections.abc import Sequence
from pathlib import Path

SAMPLE_WIDTH = 2
MIN_SAMPLE = -32768
MAX_SAMPLE = 32767


def _validate_paths(source: Path, destination: Path) -> None:
    """Valida a existência da origem e a diferença entre os caminhos."""
    if not source.is_file():
        raise FileNotFoundError(f"arquivo de entrada não encontrado: {source}")
    if source.resolve() == destination.resolve():
        raise ValueError("os arquivos de entrada e saída devem ser diferentes.")


def _require_finite(name: str, value: float) -> None:
    """Garante que ``value`` seja um número finito."""
    if not math.isfinite(value):
        raise ValueError(f"{name} deve ser um número finito.")


def _clamp_sample(value: float) -> int:
    """Arredonda e limita uma amostra aos limites de 16 bits com sinal."""
    if value <= MIN_SAMPLE:
        return MIN_SAMPLE
    if value >= MAX_SAMPLE:
        return MAX_SAMPLE
    return round(value)


def _read_pcm(source: Path) -> tuple[int, list[list[int]]]:
    """Lê um WAV PCM de 16 bits mono ou estéreo em canais separados."""
    raw = b""
    channel_count = 0
    sample_rate = 0
    try:
        with wave.open(str(source), "rb") as reader:
            channel_count = reader.getnchannels()
            if channel_count not in (1, 2):
                raise ValueError(
                    f"{source} tem {channel_count} canal(is); "
                    "apenas mono ou estéreo são suportados."
                )
            if reader.getcomptype() != "NONE":
                raise ValueError(
                    f"{source} usa compressão {reader.getcomptype()!r}; apenas PCM é suportado."
                )

            sample_width = reader.getsampwidth()
            if sample_width != SAMPLE_WIDTH:
                raise ValueError(
                    f"{source} usa {sample_width * 8} bits por amostra; "
                    "apenas 16 bits são suportados."
                )

            sample_rate = reader.getframerate()
            raw = reader.readframes(reader.getnframes())
    except (wave.Error, EOFError) as exc:
        raise ValueError(f"{source} não é um arquivo WAV válido: {exc}") from exc

    if len(raw) % (SAMPLE_WIDTH * channel_count) != 0:
        raise ValueError(f"{source} não é um arquivo WAV válido: dados truncados.")

    samples = array("h")
    samples.frombytes(raw)
    if sys.byteorder != "little":
        samples.byteswap()

    channel_samples = [samples[index::channel_count].tolist() for index in range(channel_count)]
    return sample_rate, channel_samples


def _write_pcm(destination: Path, sample_rate: int, channel_samples: list[list[int]]) -> int:
    """Grava amostras de 16 bits mono ou estéreo em ``destination``."""
    channel_count = len(channel_samples)
    frame_count = len(channel_samples[0]) if channel_samples else 0

    samples = array("h")
    if channel_count == 1:
        samples.fromlist(channel_samples[0])
    elif channel_count == 2:
        for left, right in zip(channel_samples[0], channel_samples[1], strict=True):
            samples.append(left)
            samples.append(right)
    else:
        raise ValueError("apenas arquivos mono ou estéreo são suportados.")

    if sys.byteorder != "little":
        samples.byteswap()

    with wave.open(str(destination), "wb") as writer:
        writer.setnchannels(channel_count)
        writer.setsampwidth(SAMPLE_WIDTH)
        writer.setframerate(sample_rate)
        writer.writeframes(samples.tobytes())

    return frame_count


def _resample_channel(samples: Sequence[int], output_frames: int) -> list[int]:
    """Reamostra um canal com interpolação linear preservando os extremos."""
    source_frames = len(samples)
    if output_frames <= 0 or source_frames == 0:
        return []
    if source_frames == 1:
        return [samples[0]] * output_frames
    if output_frames == 1:
        return [samples[0]]

    step = (source_frames - 1) / (output_frames - 1)
    resampled: list[int] = []
    for index in range(output_frames):
        position = index * step
        lower = int(position)
        upper = min(lower + 1, source_frames - 1)
        fraction = position - lower
        value = samples[lower] + (samples[upper] - samples[lower]) * fraction
        resampled.append(_clamp_sample(value))
    return resampled


def apply_gain(source: Path, destination: Path, factor: float) -> int:
    """Copia ``source`` para ``destination`` multiplicando a amplitude por ``factor``.

    ``factor`` deve ser maior ou igual a ``0.0``. As amostras resultantes são
    limitadas ao intervalo de 16 bits com sinal. Retorna a quantidade de frames
    gravados.

    Raises:
        FileNotFoundError: se ``source`` não existir ou não for um arquivo.
        ValueError: se o WAV não for PCM de 16 bits mono ou estéreo, se
            ``destination`` apontar para o mesmo arquivo que ``source`` ou se
            ``factor`` estiver fora do intervalo permitido.
    """
    _validate_paths(source, destination)
    _require_finite("factor", factor)
    if factor < 0.0:
        raise ValueError("factor deve ser maior ou igual a 0.0.")

    sample_rate, channel_samples = _read_pcm(source)
    transformed = [
        [_clamp_sample(sample * factor) for sample in channel] for channel in channel_samples
    ]
    return _write_pcm(destination, sample_rate, transformed)


def normalize_audio(source: Path, destination: Path, target_peak: float = 0.95) -> int:
    """Copia ``source`` para ``destination`` normalizando o pico para ``target_peak``.

    ``target_peak`` deve estar no intervalo ``(0.0, 1.0]``. Arquivos silenciosos
    são gravados sem alteração. Retorna a quantidade de frames gravados.

    Raises:
        FileNotFoundError: se ``source`` não existir ou não for um arquivo.
        ValueError: se o WAV não for PCM de 16 bits mono ou estéreo, se
            ``destination`` apontar para o mesmo arquivo que ``source`` ou se
            ``target_peak`` estiver fora do intervalo permitido.
    """
    _validate_paths(source, destination)
    _require_finite("target_peak", target_peak)
    if not 0.0 < target_peak <= 1.0:
        raise ValueError("target_peak deve estar no intervalo (0.0, 1.0].")

    sample_rate, channel_samples = _read_pcm(source)
    peak = max(
        (abs(sample) for channel in channel_samples for sample in channel),
        default=0,
    )
    if peak == 0:
        return _write_pcm(destination, sample_rate, channel_samples)

    scale = target_peak * MAX_SAMPLE / peak
    normalized = [
        [_clamp_sample(sample * scale) for sample in channel] for channel in channel_samples
    ]
    return _write_pcm(destination, sample_rate, normalized)


def apply_echo(
    source: Path,
    destination: Path,
    delay_ms: float = 180.0,
    decay: float = 0.4,
) -> int:
    """Adiciona um eco atrasado e atenuado ao áudio de ``source``.

    ``delay_ms`` deve ser maior que ``0.0`` e ``decay`` deve estar no intervalo
    ``[0.0, 1.0]``. O arquivo de saída é estendido pela cauda do eco. Retorna a
    quantidade de frames gravados.

    Raises:
        FileNotFoundError: se ``source`` não existir ou não for um arquivo.
        ValueError: se o WAV não for PCM de 16 bits mono ou estéreo, se
            ``destination`` apontar para o mesmo arquivo que ``source`` ou se
            ``delay_ms`` ou ``decay`` estiverem fora do intervalo permitido.
    """
    _validate_paths(source, destination)
    _require_finite("delay_ms", delay_ms)
    _require_finite("decay", decay)
    if delay_ms <= 0.0:
        raise ValueError("delay_ms deve ser maior que 0.0.")
    if not 0.0 <= decay <= 1.0:
        raise ValueError("decay deve estar no intervalo [0.0, 1.0].")

    sample_rate, channel_samples = _read_pcm(source)
    delay_frames = max(1, round(sample_rate * delay_ms / 1000.0))

    echoed: list[list[int]] = []
    for channel in channel_samples:
        frame_count = len(channel)
        output_frames = frame_count + delay_frames
        output: list[int] = []
        for index in range(output_frames):
            value = float(channel[index]) if index < frame_count else 0.0
            if index >= delay_frames:
                value += channel[index - delay_frames] * decay
            output.append(_clamp_sample(value))
        echoed.append(output)

    return _write_pcm(destination, sample_rate, echoed)


def time_stretch(source: Path, destination: Path, rate: float) -> int:
    """Altera a duração do áudio por ``rate`` mantendo a taxa de amostragem.

    ``rate`` deve ser maior que ``0.0``. Valores maiores que ``1.0`` aceleram e
    encurtam o áudio; valores menores que ``1.0`` desaceleram e alongam. Retorna
    a quantidade de frames gravados.

    Raises:
        FileNotFoundError: se ``source`` não existir ou não for um arquivo.
        ValueError: se o WAV não for PCM de 16 bits mono ou estéreo, se
            ``destination`` apontar para o mesmo arquivo que ``source`` ou se
            ``rate`` estiver fora do intervalo permitido.
    """
    _validate_paths(source, destination)
    _require_finite("rate", rate)
    if rate <= 0.0:
        raise ValueError("rate deve ser maior que 0.0.")

    sample_rate, channel_samples = _read_pcm(source)
    frame_count = len(channel_samples[0]) if channel_samples else 0
    if frame_count == 0:
        return _write_pcm(destination, sample_rate, channel_samples)

    output_frames = max(1, round(frame_count / rate))
    stretched = [_resample_channel(channel, output_frames) for channel in channel_samples]
    return _write_pcm(destination, sample_rate, stretched)


def pitch_shift(source: Path, destination: Path, semitones: float) -> int:
    """Altera o tom do áudio em ``semitones`` mantendo duração e taxa originais.

    O áudio é reamostrado por ``2.0 ** (semitones / 12.0)`` e a duração é
    compensada para preservar a quantidade original de frames. Retorna a
    quantidade de frames gravados.

    Raises:
        FileNotFoundError: se ``source`` não existir ou não for um arquivo.
        ValueError: se o WAV não for PCM de 16 bits mono ou estéreo, se
            ``destination`` apontar para o mesmo arquivo que ``source`` ou se
            ``semitones`` não produzir um fator de tom finito e positivo.
    """
    _validate_paths(source, destination)
    _require_finite("semitones", semitones)

    pitch_factor = 0.0
    try:
        pitch_factor = 2.0 ** (semitones / 12.0)
    except OverflowError as exc:
        raise ValueError("semitones fora do intervalo suportado.") from exc
    if not math.isfinite(pitch_factor) or pitch_factor <= 0.0:
        raise ValueError("semitones fora do intervalo suportado.")

    sample_rate, channel_samples = _read_pcm(source)
    frame_count = len(channel_samples[0]) if channel_samples else 0
    if frame_count == 0:
        return _write_pcm(destination, sample_rate, channel_samples)

    shifted: list[list[int]] = []
    for channel in channel_samples:
        intermediate_frames = max(1, round(frame_count / pitch_factor))
        intermediate = _resample_channel(channel, intermediate_frames)
        shifted.append([intermediate[index % len(intermediate)] for index in range(frame_count)])

    return _write_pcm(destination, sample_rate, shifted)
