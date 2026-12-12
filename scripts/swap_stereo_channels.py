#!/usr/bin/env python3
"""Inverte os canais esquerdo e direito de um arquivo WAV estéreo."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fnaf_mod.audio.channels import swap_stereo_channels


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inverte os canais esquerdo e direito de um arquivo WAV estéreo."
    )
    parser.add_argument("entrada", type=Path, help="Arquivo WAV de origem.")
    parser.add_argument("saida", type=Path, help="Arquivo WAV de destino.")
    parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help="Sobrescreve o arquivo de saída se ele já existir.",
    )
    args = parser.parse_args(argv)

    source: Path = args.entrada
    destination: Path = args.saida

    if not source.is_file():
        parser.error(f"arquivo de entrada não encontrado: {source}")
    if source.resolve() == destination.resolve():
        parser.error("a saída deve ser diferente da entrada")
    if destination.exists() and not args.force:
        parser.error(f"o arquivo de saída já existe: {destination} (use --force para sobrescrever)")

    try:
        frames = swap_stereo_channels(source, destination)
    except (OSError, ValueError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1

    print(f"OK: {frames} frames gravados em {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
