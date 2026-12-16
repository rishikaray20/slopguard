"""Helpers shared by the output formats: every string is sanitised before it is emitted."""

from slopguard.domain.package import PackageRef
from slopguard.domain.risk import Decision
from slopguard.domain.text import sanitize_line
from slopguard.ports.report import CheckReport, Finding


def ecosystem_of(finding: Finding) -> str:
    requirement = finding.requirement
    return str(
        requirement.name.ecosystem if isinstance(requirement, PackageRef) else requirement.ecosystem
    )


def clean(text: str) -> str:
    return sanitize_line(text, 500)


def summary(report: CheckReport) -> dict[str, int]:
    return {
        "blocked": report.count(Decision.BLOCK),
        "warned": report.count(Decision.WARN),
        "allowed": report.count(Decision.ALLOW),
        "unchanged": report.unchanged,
        "issues": len(report.issues),
    }
