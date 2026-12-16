"""Risk signals (one class each, registered explicitly in bootstrap) and their ids."""

from slopguard.domain.risk import SignalId

EXISTENCE = SignalId("existence")
KNOWN_MALICIOUS = SignalId("known_malicious")
AGE = SignalId("age")
RELEASE_HISTORY = SignalId("release_history")
DOWNLOADS = SignalId("downloads")
TYPOSQUAT = SignalId("typosquat")
CROSS_ECOSYSTEM = SignalId("cross_ecosystem")
LOCKFILE_HISTORY = SignalId("lockfile_history")
