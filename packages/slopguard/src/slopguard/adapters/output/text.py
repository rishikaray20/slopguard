"""Human-readable report for terminals (sanitised; no colour codes are emitted)."""

from slopguard.adapters.output.common import clean, ecosystem_of, snapshot_line, summary
from slopguard.domain.risk import Decision
from slopguard.ports.report import CheckReport


def render_text(report: CheckReport, *, verbose: bool = False) -> str:
    counts = summary(report)
    lines = [
        f"slopguard: {counts['blocked']} blocked, {counts['warned']} warned, "
        f"{counts['allowed']} allowed"
        + (
            f" ({counts['unchanged']} unchanged since the base revision)"
            if report.unchanged
            else ""
        )
    ]
    for finding in report.findings:
        if finding.decision is Decision.ALLOW and not verbose:
            continue
        where = (
            ", ".join(f"{clean(loc.path)}:{loc.line}" for loc in finding.locations)
            or "command line"
        )
        label, name = finding.decision.value.upper(), clean(finding.name)
        lines.append(f"{label:5}  {ecosystem_of(finding)}  {name}  ({where})")
        lines.extend(f"       - {clean(reason)}" for reason in finding.reasons)
    lines.extend(f"note: {clean(i.location)}: {clean(i.message)}" for i in report.issues)
    lines.extend(_provenance(report, verbose=verbose))
    return "\n".join(lines) + "\n"


def _provenance(report: CheckReport, *, verbose: bool) -> list[str]:
    """Snapshot provenance and estimated coverage, in verbose reports only."""
    return [snapshot_line(s) for s in report.snapshots] if verbose else []
