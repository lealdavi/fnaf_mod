"""Exceções da aplicação."""

from __future__ import annotations


class FnafModError(Exception):
    """Erro base da aplicação."""


class DetectionError(FnafModError):
    """Falha ao detectar ou validar uma instalação."""


class BackupError(FnafModError):
    """Falha ao criar um backup."""


class RestoreError(FnafModError):
    """Falha ao restaurar um backup."""


class ManifestError(FnafModError):
    """Manifesto ausente, inválido ou incompatível."""


class IntegrityError(FnafModError):
    """Arquivo escrito não corresponde ao conteúdo esperado."""


class TransformationError(FnafModError):
    """Transformação ausente ou inválida."""


class RollbackError(FnafModError):
    """Falha ao reverter uma aplicação parcial."""


class UnsafePathError(FnafModError):
    """Caminho que escapa da raiz permitida."""
