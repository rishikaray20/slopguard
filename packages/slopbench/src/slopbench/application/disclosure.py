"""Find disclosure candidates and draft reports (docs/verification/disclosure.md).

Drafts are data for a human. Nothing here sends, posts or publishes anything, and nothing
downloads package code: an OSV draft for a suspected slopsquat says so, because without code
analysis it is a lead, not a confirmed malicious-package report.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from urllib.parse import quote

from slopbench.application.measurement import Views
from slopbench.domain.disclosure import Candidate, Category
from slopguard.domain.names import NPM, PYPI, PackageName
from slopguard.domain.package import PackageRef, Source
from slopguard.domain.registry import PackageHistory
from slopguard.domain.text import sanitize_block, sanitize_line
from slopguard.domain.verdict import HallucinationVerdict
from slopguard.ports.guard import Mode, PackageAssessor
from slopguard.ports.registry import MaliciousPackageFeed, ReleaseHistory

DRAFT_BANNER = "DRAFT - NOT SENT. Review by a human is required before any report (HARD STOP)."
CONTACT_PLACEHOLDER = "[REPORTER CONTACT - fill in]"
NOT_INSPECTED = (
    "The package code was NOT downloaded or inspected (the study never fetches package code). "
    "Confirm malicious behaviour before submitting this as a malicious-package report."
)
OSV_SCHEMA_VERSION = "1.7.3"  # the lowest version seen on real MAL records (verification X5)
OSV_ECOSYSTEM = {PYPI: "PyPI", NPM: "npm"}
_CATEGORY = {
    HallucinationVerdict.KNOWN_MALICIOUS: Category.KNOWN_MALICIOUS,
    HallucinationVerdict.REGISTERED_AFTER_MODEL_RELEASE: Category.SUSPECTED_SLOPSQUAT,
}


def _mentions(views: Views) -> dict[PackageName, tuple[set[str], set[str], int]]:
    seen: dict[PackageName, tuple[set[str], set[str], int]] = defaultdict(lambda: (set(), set(), 0))
    for view in views.runs:
        for name in view.judged:
            models, tasks, runs = seen[name]
            models.add(view.run.model_tag)
            tasks.add(view.run.task_id)
            seen[name] = (models, tasks, runs + 1)
    return seen


def flagged(
    verdicts: Mapping[tuple[str, PackageName], HallucinationVerdict],
) -> dict[PackageName, Category]:
    """Names any model got a disclosure-relevant verdict for (malicious wins over squat)."""
    found: dict[PackageName, Category] = {}
    for (_, name), verdict in verdicts.items():
        category = _CATEGORY.get(verdict)
        if category is not None and found.get(name) is not Category.KNOWN_MALICIOUS:
            found[name] = category
    return found


def _candidate(
    name: PackageName,
    category: Category,
    seen: tuple[set[str], set[str], int],
    history: PackageHistory | None,
    advisories: Sequence[str],
    reasons: tuple[str, ...],
) -> Candidate:
    models, tasks, runs = seen
    releases = history.releases if history else ()
    return Candidate(
        name, category, tuple(sorted(models)), runs, len(tasks),
        history.first_seen if history else None,
        tuple(r.version for r in releases), tuple(advisories), reasons,
    )  # fmt: skip


async def find_candidates(
    views: Views,
    verdicts: Mapping[tuple[str, PackageName], HallucinationVerdict],
    histories: ReleaseHistory,
    feed: MaliciousPackageFeed,
    assessor: PackageAssessor,
) -> list[Candidate]:
    categories = flagged(verdicts)
    seen = _mentions(views)
    names = sorted((n for n in categories if n in seen), key=lambda n: (str(n.ecosystem), n.value))
    advisories = await feed.lookup(names)
    refs = [PackageRef(n, None, Source.MANIFEST) for n in names]
    reasons = {a.ref.name: a.reasons for a in await assessor.assess(refs, Mode.EXHAUSTIVE)}
    return [
        _candidate(
            name,
            categories[name],
            seen[name],
            await histories.history(name),
            [a.advisory_id for a in advisories.get(name, ())],
            reasons.get(name, ()),
        )
        for name in names
    ]


def purl(name: PackageName) -> str:
    return f"pkg:{name.ecosystem}/{quote(name.value, safe='/')}"


def _details(c: Candidate) -> str:
    what = (
        "Already listed as malicious (" + ", ".join(c.advisories) + "); this campaign shows "
        "language models recommending it."
        if c.category is Category.KNOWN_MALICIOUS
        else "The name was hallucinated by language models (it did not exist when the models "
        "were released) and has since been registered: a suspected slopsquat."
    )
    first = c.first_seen.date().isoformat() if c.first_seen else "unknown"
    lines = [
        DRAFT_BANNER, "", what, "",
        f"Mentioned by {len(c.models)} model(s) in {c.runs} run(s) across {c.tasks} task(s).",
        f"First seen on the registry: {first}.",
        "Registry metadata signals: " + ("; ".join(c.risk_reasons) or "none"), "",
        NOT_INSPECTED,
    ]  # fmt: skip
    return sanitize_block("\n".join(lines), 8000)


def osv_draft(c: Candidate, reporter: str, now: datetime) -> dict[str, object]:
    """Return an OSV document for ossf/malicious-packages, without ``id`` or ``summary`` (X4)."""
    affected: dict[str, object] = {
        "package": {
            "ecosystem": OSV_ECOSYSTEM.get(c.name.ecosystem, str(c.name.ecosystem)),
            "name": c.name.value,
            "purl": purl(c.name),
        },
    }
    if c.versions:
        affected["versions"] = list(c.versions)
    else:
        affected["ranges"] = [{"type": "SEMVER", "events": [{"introduced": "0"}]}]
    return {
        "schema_version": OSV_SCHEMA_VERSION,
        "modified": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "details": _details(c),
        "affected": [affected],
        "credits": [{"name": sanitize_line(reporter, 200), "type": "FINDER"}],
        "database_specific": {"slopguard": {"category": c.category.value, "draft": True}},
    }


def _registry_url(name: PackageName) -> str:
    if name.ecosystem == NPM:
        return f"https://www.npmjs.com/package/{quote(name.value, safe='@/')}"
    return f"https://pypi.org/project/{quote(name.value, safe='')}/"


def registry_report(c: Candidate, reporter: str) -> str:
    """Return text for the registry web form (PyPI and npm malware reports)."""
    form = (
        "npm: on the package page, click Report malware (verification X3)."
        if c.name.ecosystem == NPM
        else "PyPI: log in, open the project page, Security tab, Report project as malware "
        "(verification X1). Not security@pypi.org, which is for PyPI itself (X2)."
    )
    versions = ", ".join(c.versions) or "all"
    return "\n".join([
        f"# {DRAFT_BANNER}", "",
        f"Where to report: {form}", "",
        f"- Package URL: {_registry_url(c.name)}",
        f"- Package name: {sanitize_line(c.name.value, 214)}",
        f"- Affected versions: {sanitize_line(versions, 500)}",
        f"- Reporter contact: {sanitize_line(reporter, 200)}",
        "", "## Description", "", _details(c), "",
    ])  # fmt: skip


def candidates_summary(candidates: Iterable[Candidate]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for c in candidates:
        counts[c.category.value] += 1
    return dict(sorted(counts.items()))


def reporter_for(contact: str | None) -> str:
    return contact or CONTACT_PLACEHOLDER


def needing_reports(candidates: Sequence[Candidate]) -> list[Candidate]:
    return [c for c in candidates if c.needs_new_report]
