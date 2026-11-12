"""Testes do contrato de integridade."""

from pathlib import Path

from fnaf_mod.integrity import IntegrityIssue, IntegrityManager


class FakeIntegrityManager(IntegrityManager):
    """Integrity manager de teste."""

    def verify(self, root: Path) -> tuple[IntegrityIssue, ...]:
        return (IntegrityIssue(path=root / "missing.bin"),)


def test_fake_integrity_manager_reports_issue() -> None:
    issues = FakeIntegrityManager().verify(Path("/tmp/fnaf-mod"))

    assert len(issues) == 1
    assert issues[0].path.name == "missing.bin"
