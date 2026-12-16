"""Pure feature-to-score functions used by the risk signals (higher means riskier, in [0, 1]).

The breakpoints are priors, documented in ADR 0009: the shipped policy weights them; fitting on
labelled dev data can re-weight signals but does not change these shapes.
"""

import math
from datetime import timedelta

from slopguard.domain.registry import PackageHistory

AGE_STEPS = ((timedelta(days=7), 1.0), (timedelta(days=30), 0.7), (timedelta(days=90), 0.4))
AGE_YEAR_SCORE = 0.15
DOWNLOADS_SATURATION = 100_000  # weekly downloads at which the score reaches 0
SINGLE_RELEASE_SCORE = 0.6
FEW_RELEASES = 3
SOLO_MAINTAINER_SCORE = 0.3
SIMILARITY_FLOOR = 0.85  # below this a name is not considered a look-alike


def age_score(age: timedelta | None) -> float:
    """Young packages are riskier; a package with no visible releases counts as brand new."""
    if age is None:
        return 1.0
    for limit, score in AGE_STEPS:
        if age < limit:
            return score
    return AGE_YEAR_SCORE if age < timedelta(days=365) else 0.0


def downloads_score(weekly: float) -> float:
    """Log-scaled: 0 downloads gives 1.0, DOWNLOADS_SATURATION or more gives 0.0."""
    if weekly <= 0:
        return 1.0
    ratio = math.log10(weekly + 1) / math.log10(DOWNLOADS_SATURATION + 1)
    return max(0.0, 1.0 - ratio)


def history_score(history: PackageHistory) -> float:
    """Thin history (few releases, one maintainer) is typical of throwaway or squatted packages."""
    score = 0.0
    if history.release_count <= 1:
        score += SINGLE_RELEASE_SCORE
    elif history.release_count < FEW_RELEASES:
        score += SINGLE_RELEASE_SCORE / 2
    if history.maintainer_count <= 1:
        score += SOLO_MAINTAINER_SCORE
    return min(1.0, score)


def similarity_score(similarity: float, edit_distance: int) -> float:
    """Near-identical to a popular name (but not that name) suggests a typosquat."""
    if similarity < SIMILARITY_FLOOR:
        return 0.0
    closeness = (similarity - SIMILARITY_FLOOR) / (1.0 - SIMILARITY_FLOOR)
    bonus = 0.2 if edit_distance <= 1 else 0.0
    return min(1.0, 0.6 + 0.2 * closeness + bonus)
