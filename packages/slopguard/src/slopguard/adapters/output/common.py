"""Helpers shared by the output formats: every string is sanitised before it is emitted."""

from slopguard.domain.package import PackageRef
from slopguard.domain.registry import COVERAGE_LABEL, RegistrySnapshot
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


def _percent(share: float) -> str:
    percent = share * 100
    return "<0.001%" if 0 < percent < 0.001 else f"{percent:.3g}%"  # noqa: PLR2004 - display floor


def snapshot_entry(snapshot: RegistrySnapshot) -> dict[str, object]:
    """Provenance of one name snapshot; the coverage share is labelled "estimated"."""
    total, share = snapshot.total, snapshot.coverage_share
    coverage = None
    if total is not None and share is not None:
        coverage = {
            "share": float(f"{share:.4g}"),  # four significant digits
            "names": snapshot.name_count,
            "estimated_total": total.count,
            "basis": clean(total.basis),
            "label": COVERAGE_LABEL,
        }
    return {
        "ecosystem": str(snapshot.ecosystem),
        "taken_at": snapshot.taken_at.isoformat(),
        "source": clean(snapshot.source),
        "completeness": snapshot.completeness.value,
        "names": snapshot.name_count,
        "coverage": coverage,
    }


def snapshot_line(snapshot: RegistrySnapshot) -> str:
    total, share = snapshot.total, snapshot.coverage_share
    line = (
        f"snapshot: {snapshot.ecosystem} {snapshot.completeness.value}, "
        f"{snapshot.name_count:,} names from {clean(snapshot.source)}, "
        f"taken {snapshot.taken_at.isoformat(timespec='seconds')}"
    )
    if total is not None and share is not None:
        line += (
            f"; coverage {_percent(share)} of {total.count:,} "
            f"({COVERAGE_LABEL}; {clean(total.basis)})"
        )
    return line
