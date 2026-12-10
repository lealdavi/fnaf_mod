"""Nomes e caminhos padrão da aplicação."""

from pathlib import Path

SCHEMA_VERSION = 1

BACKUP_DIR_NAME = ".fnaf-mod-backup"
FILES_DIR_NAME = "files"
MANIFEST_NAME = "manifest.json"
EXPECTED_MANIFEST_NAME = "expected.json"
STATE_NAME = "state.json"
STAGING_PREFIX = ".fnaf-mod-restore-"

DEFAULT_LOG_NAME = "fnaf-mod.log"


def backup_directory(root: Path) -> Path:
    """Retorna o diretório de backup padrão para uma instalação."""
    return root / BACKUP_DIR_NAME
