"""Testes do contrato de integridade."""

from pathlib import Path

from fnaf_mod.integrity import IntegrityIssue, IntegrityManager


class FakeIntegrityManager(IntegrityManager):
    """Integrity manager de teste."""

    def verify(self, root: Path, manifest: Path) -> tuple[IntegrityIssue, ...]:
        return (IntegrityIssue(path=root / "missing.bin"),)


def test_fake_integrity_manager_reports_issue(tmp_path: Path) -> None:
    root = tmp_path / "fnaf-mod"
    root.mkdir()

    issues = FakeIntegrityManager().verify(root, tmp_path / "manifest.json")

    assert len(issues) == 1
    assert issues[0].path.name == "missing.bin"
