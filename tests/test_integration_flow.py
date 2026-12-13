"""Teste de integração ponta a ponta do ciclo de vida da CLI."""

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from typer.testing import CliRunner

from fnaf_mod.apply import Transformation, TransformStep, register_transformation
from fnaf_mod.cli.app import app
from fnaf_mod.game_detector import GameInstallation
from fnaf_mod.paths import EXPECTED_MANIFEST_NAME, MANIFEST_NAME

PRIMARY = "FiveNightsatFreddys4.exe"
ORIGINAL_WAV = b"RIFF-original-audio"
MODDED_WAV = b"RIFF-modded-audio"


class WavRewriteTransformation(Transformation):
    """Transformação real do fluxo: reescreve todos os arquivos .wav."""

    name = "wav-rewrite"

    def plan(self, installation: GameInstallation) -> tuple[TransformStep, ...]:
        return tuple(
            TransformStep(
                path=wav.relative_to(installation.root).as_posix(),
                payload=MODDED_WAV,
            )
            for wav in sorted(installation.root.glob("*.wav"))
        )


def test_full_cli_lifecycle(cli_runner: CliRunner, tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    (root / PRIMARY).write_bytes(b"MZ")
    (root / "music.wav").write_bytes(ORIGINAL_WAV)
    (root / "ambience.wav").write_bytes(b"RIFF-ambience")
    original = {wav.name: wav.read_bytes() for wav in root.glob("*.wav")}
    log_path = tmp_path / "logs" / "flow.jsonl"
    backup_dir = root / ".fnaf-mod-backup"
    register_transformation(WavRewriteTransformation())

    before = cli_runner.invoke(
        app,
        ["--log-file", str(log_path), "--jsonl", "status", "--root", str(root), "--json"],
    )
    assert before.exit_code == 0
    before_payload: dict[str, object] = json.loads(before.stdout)
    assert before_payload["has_backup"] is False
    assert before_payload["has_expected"] is False

    applied = cli_runner.invoke(
        app,
        [
            "--log-file",
            str(log_path),
            "--jsonl",
            "apply",
            "--root",
            str(root),
            "--transformation",
            "wav-rewrite",
            "--yes",
        ],
    )
    assert applied.exit_code == 0
    assert (backup_dir / MANIFEST_NAME).is_file()
    assert (backup_dir / EXPECTED_MANIFEST_NAME).is_file()
    assert log_path.is_file()
    assert (root / "music.wav").read_bytes() == MODDED_WAV
    assert (root / "ambience.wav").read_bytes() == MODDED_WAV

    after = cli_runner.invoke(
        app,
        ["--log-file", str(log_path), "--jsonl", "status", "--root", str(root), "--json"],
    )
    assert after.exit_code == 0
    after_payload: dict[str, object] = json.loads(after.stdout)
    assert after_payload["has_backup"] is True
    assert after_payload["has_expected"] is True
    assert after_payload["issues"] == 0

    verified = cli_runner.invoke(
        app,
        ["--log-file", str(log_path), "--jsonl", "verify", "--root", str(root)],
    )
    assert verified.exit_code == 0
    assert "Integridade OK" in verified.stdout

    (root / "music.wav").write_bytes(b"tampered")
    tampered = cli_runner.invoke(
        app,
        ["--log-file", str(log_path), "--jsonl", "verify", "--root", str(root), "--json"],
    )
    assert tampered.exit_code == 1
    tampered_issues: list[dict[str, object]] = json.loads(tampered.stdout)
    assert len(tampered_issues) == 1
    assert str(tampered_issues[0]["path"]).endswith("music.wav")
    assert tampered_issues[0]["kind"] == "modified"

    restored = cli_runner.invoke(
        app,
        ["--log-file", str(log_path), "--jsonl", "restore", "--root", str(root), "--yes"],
    )
    assert restored.exit_code == 0
    for name, content in original.items():
        assert (root / name).read_bytes() == content
    assert not (backup_dir / EXPECTED_MANIFEST_NAME).exists()

    final = cli_runner.invoke(
        app,
        ["--log-file", str(log_path), "--jsonl", "verify", "--root", str(root)],
    )
    assert final.exit_code == 0
    assert "Integridade OK" in final.stdout

    for handler in logging.getLogger().handlers:
        if isinstance(handler, logging.FileHandler):
            handler.flush()
    records: list[dict[str, object]] = [
        json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()
    ]
    assert [str(record["command"]) for record in records] == [
        "status",
        "status",
        "apply",
        "apply",
        "status",
        "status",
        "verify",
        "verify",
        "verify",
        "verify",
        "restore",
        "restore",
        "verify",
        "verify",
    ]
    assert [str(record["event"]) for record in records] == [
        "command_start",
        "command_ok",
        "command_start",
        "command_ok",
        "command_start",
        "command_ok",
        "command_start",
        "command_ok",
        "command_start",
        "command_ok",
        "command_start",
        "command_ok",
        "command_start",
        "command_ok",
    ]
    timestamps = [datetime.fromisoformat(str(record["timestamp"])) for record in records]
    assert all(
        timestamp.tzinfo is not None and timestamp.utcoffset() == timedelta(0)
        for timestamp in timestamps
    )
    assert timestamps == sorted(timestamps)
    assert all(timestamp.tzinfo == UTC for timestamp in timestamps)
