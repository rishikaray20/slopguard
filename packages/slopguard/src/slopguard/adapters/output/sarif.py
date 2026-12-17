"""SARIF 2.1.0 for GitHub code scanning (docs/verification/github-actions.md, section 6).

Emits ``$schema``, rules with short/full descriptions and help, one result per finding and
location, ``level``, ``partialFingerprints`` and a ``region.startLine``. Allowed packages produce
no result.
"""

import hashlib
import json

from slopguard.adapters.output.common import clean, ecosystem_of, snapshot_entry
from slopguard.domain.risk import Decision
from slopguard.ports.report import CheckReport, Finding, FindingKind

SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
INFORMATION_URI = "https://github.com/OWNER/slopguard"
RULES = {
    FindingKind.NOT_FOUND: (
        "SG001",
        "Package does not exist",
        (
            "The requested package name does not exist on the registry. It may be a "
            "hallucinated name; if someone registers it later, installing it would run their code."
        ),
    ),
    FindingKind.MALICIOUS: (
        "SG002",
        "Known malicious package",
        "The package has a malicious-package advisory (OSV MAL- id).",
    ),
    FindingKind.RISK: (
        "SG003",
        "Risky package metadata",
        (
            "Registry metadata (age, downloads, release history, look-alike name) suggests the "
            "package may be squatted or untrustworthy."
        ),
    ),
    FindingKind.UNVERIFIED: (
        "SG004",
        "Package could not be verified",
        "The registry could not be reached, so the package was not checked.",
    ),
    FindingKind.DIRECT: (
        "SG005",
        "Direct reference",
        "The dependency is a URL, VCS or path reference, so registry checks do not apply.",
    ),
    FindingKind.UNRESOLVED: (
        "SG006",
        "Dependencies could not be resolved safely",
        (
            "The package manager could not resolve this requirement without running package "
            "code (no wheel, a direct reference or a resolver failure), so its dependencies "
            "were not checked."
        ),
    ),
}
LEVEL = {Decision.BLOCK: "error", Decision.WARN: "warning", Decision.ALLOW: "note"}


def _rules() -> list[dict[str, object]]:
    return [
        {
            "id": rule_id,
            "name": kind.value,
            "shortDescription": {"text": short},
            "fullDescription": {"text": full},
            "help": {"text": f"{full} Review the dependency before installing it."},
        }
        for kind, (rule_id, short, full) in RULES.items()
    ]


def _results(finding: Finding) -> list[dict[str, object]]:
    rule_id = RULES[finding.kind][0]
    message = f"{clean(finding.name)}: " + "; ".join(clean(r) for r in finding.reasons)
    fingerprint = hashlib.sha256(
        f"{rule_id}/{ecosystem_of(finding)}/{finding.name}".encode()
    ).hexdigest()
    return [
        {
            "ruleId": rule_id,
            "level": LEVEL[finding.decision],
            "message": {"text": message},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": clean(location.path).replace("\\", "/")},
                        "region": {"startLine": location.line},
                    }
                }
            ],
            "partialFingerprints": {"slopguardFinding/v1": fingerprint},
        }
        for location in finding.locations
    ]


def render_sarif(report: CheckReport, version: str) -> str:
    results = [r for f in report.findings if f.kind is not FindingKind.OK for r in _results(f)]
    driver = {
        "name": "slopguard",
        "version": version,
        "informationUri": INFORMATION_URI,
        "rules": _rules(),
    }
    run: dict[str, object] = {"tool": {"driver": driver}, "results": results}
    if report.snapshots:  # SARIF property bag (section 3.8): snapshot provenance and coverage
        run["properties"] = {"slopguardSnapshots": [snapshot_entry(s) for s in report.snapshots]}
    document = {"$schema": SARIF_SCHEMA, "version": "2.1.0", "runs": [run]}
    return json.dumps(document, indent=2, sort_keys=True) + "\n"
