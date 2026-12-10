"""Verificação de integridade baseada no manifesto."""

from __future__ import annotations

import os
from pathlib import Path

from fnaf_mod.backup.manifest import BackupManifest, ManifestEntry
from fnaf_mod.fs import ensure_within, safe_relative_path, sha256_file
from fnaf_mod.integrity.manager import IntegrityIssue, IntegrityManager
from fnaf_mod.paths import BACKUP_DIR_NAME, STAGING_PREFIX


class ManifestIntegrityManager(IntegrityManager):
    """Compara os arquivos da instalação com os hashes do manifesto."""

    def verify(
        self,
        root: Path,
        manifest: Path,
        *,
        include_extra: bool = False,
    ) -> tuple[IntegrityIssue, ...]:
        """Retorna divergências; opcionalmente inclui arquivos não previstos."""
        root = root.resolve()
        backup_manifest = BackupManifest.load(manifest)
        expected = {entry.path: entry for entry in backup_manifest.entries}
        issues: list[IntegrityIssue] = []
        for path, entry in expected.items():
            relative = safe_relative_path(path)
            target = ensure_within(root, root / relative)
            if not target.is_file():
                issues.append(IntegrityIssue(path=target, expected=entry.sha256, kind="missing"))
                continue
            try:
                actual = sha256_file(target)
            except OSError:
                issues.append(IntegrityIssue(path=target, expected=entry.sha256, kind="unreadable"))
                continue
            if actual != entry.sha256:
                issues.append(IntegrityIssue(path=target, expected=entry.sha256, actual=actual))
        if include_extra:
            for extra in self._extra_files(root, expected):
                issues.append(IntegrityIssue(path=extra, kind="extra"))
        return tuple(issues)

    @staticmethod
    def _extra_files(root: Path, expected: dict[str, ManifestEntry]) -> list[Path]:
        extras: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(root):
            base = Path(dirpath)
            dirnames[:] = [
                name
                for name in dirnames
                if name != BACKUP_DIR_NAME and not name.startswith(STAGING_PREFIX)
            ]
            for filename in filenames:
                path = base / filename
                if path.relative_to(root).as_posix() not in expected:
                    extras.append(path)
        return extras
