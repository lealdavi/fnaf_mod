"""Manipulação de canais de arquivos WAV."""

import wave
from pathlib import Path

FRAMES_PER_CHUNK = 8192


def swap_stereo_channels(source: Path, destination: Path) -> int:
    """Copia ``source`` para ``destination`` trocando os canais esquerdo e direito.

    ``source`` deve ser um arquivo WAV PCM estéreo. O destino é sobrescrito e a
    origem permanece inalterada. Retorna a quantidade de frames gravados.

    Raises:
        FileNotFoundError: se ``source`` não existir ou não for um arquivo.
        ValueError: se ``source`` não for um WAV PCM estéreo válido ou se
            ``destination`` apontar para o mesmo arquivo que ``source``.
    """
    if not source.is_file():
        raise FileNotFoundError(f"arquivo de entrada não encontrado: {source}")
    if source.resolve() == destination.resolve():
        raise ValueError("os arquivos de entrada e saída devem ser diferentes.")

    frames_written = 0
    try:
        with wave.open(str(source), "rb") as reader:
            channels = reader.getnchannels()
            if channels != 2:
                raise ValueError(
                    f"{source} tem {channels} canal(is); "
                    "é necessário um arquivo estéreo (2 canais)."
                )
            if reader.getcomptype() != "NONE":
                raise ValueError(
                    f"{source} usa compressão {reader.getcomptype()!r}; apenas PCM é suportado."
                )

            sample_width = reader.getsampwidth()
            if sample_width not in (1, 2, 3, 4):
                raise ValueError(f"largura de amostra não suportada: {sample_width} bytes.")

            frame_width = sample_width * 2
            params = reader.getparams()

            with wave.open(str(destination), "wb") as writer:
                writer.setparams(params)
                while chunk := reader.readframes(FRAMES_PER_CHUNK):
                    swapped = bytearray(chunk)
                    for offset in range(0, len(chunk), frame_width):
                        left = offset
                        right = offset + sample_width
                        end = offset + frame_width
                        swapped[left:right] = chunk[right:end]
                        swapped[right:end] = chunk[left:right]
                    writer.writeframes(swapped)
                    frames_written += len(chunk) // frame_width
    except (wave.Error, EOFError) as exc:
        raise ValueError(f"{source} não é um arquivo WAV válido: {exc}") from exc

    return frames_written
