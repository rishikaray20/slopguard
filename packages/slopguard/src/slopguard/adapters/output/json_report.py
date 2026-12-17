"""Machine-readable JSON report (schema version 1, stable keys)."""

import json

from slopguard.adapters.output.common import clean, ecosystem_of, snapshot_entry, summary
from slopguard.ports.report import CheckReport

SCHEMA_VERSION = 1


def render_json(report: CheckReport) -> str:
    document = {
        "schema_version": SCHEMA_VERSION,
        "summary": summary(report),
        "findings": [
            {
                "ecosystem": ecosystem_of(f),
                "name": clean(f.name),
                "decision": f.decision.value,
                "kind": f.kind.value,
                "score": round(f.score, 4),
                "reasons": [clean(r) for r in f.reasons],
                "locations": [{"path": clean(loc.path), "line": loc.line} for loc in f.locations],
            }
            for f in report.findings
        ],
        "issues": [
            {"location": clean(i.location), "message": clean(i.message)} for i in report.issues
        ],
        "snapshots": [snapshot_entry(s) for s in report.snapshots],
    }
    return json.dumps(document, indent=2, sort_keys=True) + "\n"
