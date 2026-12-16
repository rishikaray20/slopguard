"""Small constructors shared by the signal classes."""

from slopguard.domain.risk import Decision, RiskSignalResult, SignalId, SignalStatus


def scored(signal: SignalId, score: float, reason: str) -> RiskSignalResult:
    return RiskSignalResult(signal, max(0.0, min(1.0, score)), reason)


def unavailable(signal: SignalId, reason: str, forced: Decision | None = None) -> RiskSignalResult:
    return RiskSignalResult(signal, 0.0, reason, SignalStatus.UNAVAILABLE, forced)
