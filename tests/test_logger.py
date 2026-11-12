"""Testes da configuração de logging."""

import logging

from fnaf_mod.logger import configure_logging


def test_configure_logging_sets_root_level() -> None:
    root = logging.getLogger()
    original_level = root.level

    try:
        configure_logging(logging.DEBUG)
        assert root.level == logging.DEBUG
    finally:
        root.setLevel(original_level)
