"""Geração de arquivos swap_*.bin para interceptação via dsound.dll."""

from __future__ import annotations

import wave
from pathlib import Path

# Tamanhos de buffer conhecidos do FNAF4
BUFFER_SIZES = {
    9600,      # Sons curtos (steps, doors)
    105840,    # Sons médios (jumpscares, footsteps)
    211680,    # Sons longos (ambience, breathing, laughter)
}


def wav_to_swap_bin(wav_path: Path, buffer_size: int) -> bytes:
    """Converte um WAV para swap_*.bin extraindo exatamente buffer_size bytes.
    
    O WAV é lido e os dados de áudio são repetidos/padronizados para formar
    exatamente buffer_size bytes de dados PCM.
    
    Args:
        wav_path: Caminho para o arquivo WAV fonte
        buffer_size: Tamanho exato do buffer (9600, 105840 ou 211680)
    
    Returns:
        Bytes com exatamente buffer_size bytes de dados PCM
    """
    if buffer_size not in BUFFER_SIZES:
        raise ValueError(f"buffer_size deve ser um de {BUFFER_SIZES}, não {buffer_size}")
    
    with wave.open(str(wav_path), "rb") as reader:
        # Lê todos os frames do WAV
        frames = reader.readframes(reader.getnframes())
        channels = reader.getnchannels()
        sampwidth = reader.getsampwidth()
        
        # Converte para bytes raw (sem header WAV)
        audio_data = frames
        
        # Se o áudio é menor que o buffer, repete ciclicamente
        if len(audio_data) < buffer_size:
            repeats = (buffer_size // len(audio_data)) + 1
            audio_data = audio_data * repeats
        
        # Trunca ou padroniza para o tamanho exato
        if len(audio_data) >= buffer_size:
            result = audio_data[:buffer_size]
        else:
            # Se ainda ficou menor, preenche com zeros
            result = audio_data + b'\x00' * (buffer_size - len(audio_data))
        
        return result


def create_swap_file(wav_path: Path, buffer_size: int, output_dir: Path) -> Path:
    """Cria um arquivo swap_*.bin a partir de um WAV.
    
    Args:
        wav_path: Caminho para o WAV fonte
        buffer_size: Tamanho do buffer (9600, 105840 ou 211680)
        output_dir: Diretório onde o swap_*.bin será criado
    
    Returns:
        Caminho para o swap_*.bin criado
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    swap_data = wav_to_swap_bin(wav_path, buffer_size)
    swap_path = output_dir / f"swap_{buffer_size}.bin"
    swap_path.write_bytes(swap_data)
    return swap_path


def remove_swap_files(game_root: Path) -> list[Path]:
    """Remove todos os swap_*.bin do diretório do jogo.
    
    Returns:
        Lista de arquivos removidos
    """
    removed = []
    for buffer_size in BUFFER_SIZES:
        swap_path = game_root / f"swap_{buffer_size}.bin"
        if swap_path.exists():
            swap_path.unlink()
            removed.append(swap_path)
    return removed
