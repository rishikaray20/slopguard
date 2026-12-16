"""Run the guard over the labelled set (exhaustive mode) and turn assessments into examples."""

from collections.abc import Iterable, Sequence
from datetime import datetime

from slopbench.application.fitting import Example
from slopbench.domain.labels import LabelledName, Split
from slopguard.domain.package import PackageRef, Source
from slopguard.domain.risk import SignalId, SignalStatus
from slopguard.ports.guard import Assessment, Mode, PackageAssessor

type Assessed = tuple[LabelledName, Assessment]


async def assess_labelled(
    assessor: PackageAssessor, labelled: Sequence[LabelledName], as_of: datetime | None = None
) -> list[Assessed]:
    refs = [PackageRef(item.name, None, Source.MANIFEST) for item in labelled]
    assessments = await assessor.assess(refs, Mode.EXHAUSTIVE, as_of)
    by_name = {a.ref.name: a for a in assessments}
    return [(item, by_name[item.name]) for item in labelled]


def soft_examples(
    pairs: Iterable[Assessed], split: Split, signals: Sequence[SignalId]
) -> list[Example]:
    """Examples for weight fitting: names a hard fact already decides are left out."""
    wanted = set(signals)
    examples = []
    for item, assessment in pairs:
        if item.split is not split or any(r.forced is not None for r in assessment.results):
            continue
        scores = {
            r.signal: r.score
            for r in assessment.results
            if r.status is SignalStatus.OK and r.signal in wanted
        }
        examples.append(Example(scores, item.risky))
    return examples
