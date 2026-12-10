"""Utilitários atômicos de sistema de arquivos."""

from __future__ import annotations

import hashlib
import os
import stat
import tempfile
from pathlib import Path, PurePosixPath

from fnaf_mod.errors import UnsafePathError

CHUNK_SIZE = 1024 * 1024


def sha256_file(path: Path) -> str:
    """Calcula o SHA-256 de um arquivo em blocos."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_bytes(path: Path, payload: bytes) -> None:
    """Grava bytes em um temporário e substitui o destino atomicamente."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
        temporary.chmod(mode)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def atomic_write_text(path: Path, text: str) -> None:
    """Grava texto UTF-8 de forma atômica."""
    atomic_write_bytes(path, text.encode("utf-8"))


def ensure_within(root: Path, candidate: Path) -> Path:
    """Resolve ``candidate`` e garante que ele permaneça dentro de ``root``."""
    resolved_root = root.resolve()
    resolved = candidate.resolve()
    if not resolved.is_relative_to(resolved_root):
        raise UnsafePathError(f"caminho fora da raiz {resolved_root}: {candidate}")
    return resolved


def safe_relative_path(raw: str) -> PurePosixPath:
    """Valida um caminho relativo vindo de manifesto ou transformação."""
    relative = PurePosixPath(raw)
    if not relative.parts or relative.is_absolute() or ".." in relative.parts:
        raise UnsafePathError(f"caminho inválido: {raw!r}")
    if ":" in relative.parts[0]:
        raise UnsafePathError(f"caminho inválido: {raw!r}")
    return relative
