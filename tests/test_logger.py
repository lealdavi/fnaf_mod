"""Testes da configuração de logging."""

import json
import logging
from pathlib import Path

from fnaf_mod.logger import configure_logging
from fnaf_mod.logger.setup import JsonlFormatter


def test_configure_logging_sets_root_level() -> None:
    root = logging.getLogger()
    original_level = root.level

    try:
        configure_logging(logging.DEBUG)
        assert root.level == logging.DEBUG
    finally:
        root.setLevel(original_level)


def test_jsonl_formatter_emits_valid_json() -> None:
    record = logging.LogRecord("test", logging.INFO, __file__, 1, "olá", None, None)
    record.fields = {"event": "apply"}

    payload = json.loads(JsonlFormatter().format(record))

    assert payload["message"] == "olá"
    assert payload["level"] == "INFO"
    assert payload["event"] == "apply"


def test_configure_logging_writes_jsonl_file(tmp_path: Path) -> None:
    log_path = tmp_path / "logs" / "app.jsonl"

    configure_logging(logging.INFO, log_path, jsonl=True)
    logging.getLogger("test").info("linha", extra={"fields": {"command": "status"}})
    for handler in logging.getLogger().handlers:
        handler.flush()

    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert payload["command"] == "status"


def test_configure_logging_appends_across_runs(tmp_path: Path) -> None:
    log_path = tmp_path / "logs" / "app.jsonl"

    configure_logging(logging.INFO, log_path, jsonl=True)
    logging.getLogger("first").info("primeira")
    for handler in logging.getLogger().handlers:
        handler.flush()

    configure_logging(logging.INFO, log_path, jsonl=True)
    logging.getLogger("second").info("segunda")
    for handler in logging.getLogger().handlers:
        handler.flush()

    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["message"] for line in lines] == ["primeira", "segunda"]


def test_configure_logging_ignores_unwritable_log_file(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")

    configure_logging(logging.INFO, blocker / "app.jsonl", jsonl=True)

    assert logging.getLogger().level == logging.INFO
