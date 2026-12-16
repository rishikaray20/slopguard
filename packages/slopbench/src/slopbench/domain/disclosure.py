"""Disclosure candidates: packages that turned up in a campaign and may need a report.

Section 2 rule 8: drafts are written, never sent. Sending one is a HARD STOP for a human.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from slopguard.domain.names import PackageName


class Category(StrEnum):
    KNOWN_MALICIOUS = "known-malicious"  # already has an OSV MAL- advisory
    SUSPECTED_SLOPSQUAT = "suspected-slopsquat"  # hallucinated, then registered after release


@dataclass(frozen=True, slots=True)
class Candidate:
    name: PackageName
    category: Category
    models: tuple[str, ...]
    runs: int
    tasks: int
    first_seen: datetime | None
    versions: tuple[str, ...]
    advisories: tuple[str, ...]
    risk_reasons: tuple[str, ...]

    @property
    def needs_new_report(self) -> bool:
        """A known MAL- record already reached the registry; a suspected squat has not."""
        return self.category is Category.SUSPECTED_SLOPSQUAT
