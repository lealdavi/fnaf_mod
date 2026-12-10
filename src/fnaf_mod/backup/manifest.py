"""Modelo e persistência do manifesto de backup."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from fnaf_mod.errors import ManifestError
from fnaf_mod.fs import atomic_write_text
from fnaf_mod.paths import SCHEMA_VERSION

_SHA256_LENGTH = 64
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


@dataclass(frozen=True, slots=True)
class ManifestEntry:
    """Um arquivo do backup com tamanho e hash."""

    path: str
    size: int
    sha256: str


@dataclass(frozen=True, slots=True)
class BackupManifest:
    """Manifesto de um backup."""

    root: str
    created_at: str
    entries: tuple[ManifestEntry, ...]
    schema: int = SCHEMA_VERSION

    @classmethod
    def create(cls, root: Path, entries: Iterable[ManifestEntry]) -> BackupManifest:
        """Monta um manifesto ordenado a partir das entradas informadas."""
        return cls(
            root=str(root),
            created_at=datetime.now(UTC).isoformat(timespec="seconds"),
            entries=tuple(sorted(entries, key=lambda entry: entry.path)),
        )

    def to_dict(self) -> dict[str, object]:
        """Converte o manifesto em estrutura serializável."""
        return {
            "schema": self.schema,
            "root": self.root,
            "created_at": self.created_at,
            "entries": [
                {"path": entry.path, "size": entry.size, "sha256": entry.sha256}
                for entry in self.entries
            ],
        }

    def to_json(self) -> str:
        """Serializa o manifesto como JSON estável."""
        return json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n"

    def save(self, path: Path) -> None:
        """Grava o manifesto de forma atômica."""
        atomic_write_text(path, self.to_json())

    @classmethod
    def load(cls, path: Path) -> BackupManifest:
        """Lê e valida um manifesto do disco."""
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError as exc:
            raise ManifestError(f"manifesto não encontrado: {path}") from exc
        except OSError as exc:
            raise ManifestError(f"não foi possível ler o manifesto {path}: {exc}") from exc
        return cls.from_json(text)

    @classmethod
    def from_json(cls, text: str) -> BackupManifest:
        """Valida um manifesto a partir de texto JSON."""
        try:
            payload: object = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ManifestError(f"manifesto inválido: {exc}") from exc
        if not isinstance(payload, dict):
            raise ManifestError("manifesto deve ser um objeto JSON")
        schema: object = payload.get("schema")
        root: object = payload.get("root")
        created_at: object = payload.get("created_at")
        raw_entries: object = payload.get("entries")
        if not isinstance(schema, int) or schema != SCHEMA_VERSION:
            raise ManifestError(f"versão de manifesto não suportada: {schema!r}")
        if not isinstance(root, str) or not root:
            raise ManifestError("campo 'root' inválido")
        if not isinstance(created_at, str) or not created_at:
            raise ManifestError("campo 'created_at' inválido")
        if not isinstance(raw_entries, list):
            raise ManifestError("campo 'entries' inválido")
        entries = tuple(_parse_entry(item) for item in raw_entries)
        return cls(root=root, created_at=created_at, entries=entries, schema=schema)


def _parse_entry(item: object) -> ManifestEntry:
    if not isinstance(item, dict):
        raise ManifestError("entrada de manifesto inválida")
    raw_path: object = item.get("path")
    raw_size: object = item.get("size")
    raw_sha256: object = item.get("sha256")
    if not isinstance(raw_path, str) or not raw_path:
        raise ManifestError("entrada de manifesto sem 'path'")
    if not isinstance(raw_size, int) or isinstance(raw_size, bool) or raw_size < 0:
        raise ManifestError(f"tamanho inválido para {raw_path!r}")
    if not isinstance(raw_sha256, str) or not _is_sha256(raw_sha256):
        raise ManifestError(f"hash inválido para {raw_path!r}")
    return ManifestEntry(path=raw_path, size=raw_size, sha256=raw_sha256)


def _is_sha256(value: str) -> bool:
    return len(value) == _SHA256_LENGTH and all(char in _HEX_DIGITS for char in value)
