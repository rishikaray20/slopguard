"""Builds the 4-stratum labelled set from campaign verdicts plus the popularity index (M8).

Names produced by the campaign take their split from the first task (by id) that mentioned them,
so no task contributes names to both dev and test. Popular names that no task produced are split by
name. Undetermined names are left out.
"""

from collections.abc import Iterable, Mapping

from slopbench.domain.labels import LabelledName, Split, Stratum, split_for
from slopbench.ports.results import ResultsStore
from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.verdict import HallucinationVerdict as V
from slopguard.ports.registry import PopularityIndex

HALLUCINATED = {V.NOT_FOUND, V.REGISTERED_AFTER_MODEL_RELEASE}


def stratum_for(verdicts: Iterable[V], *, popular: bool) -> Stratum | None:
    """Combine one name's verdicts across models (the most severe wins)."""
    seen = set(verdicts)
    if V.KNOWN_MALICIOUS in seen:
        return Stratum.MALICIOUS
    if seen & HALLUCINATED:
        return Stratum.HALLUCINATED
    if V.EXISTS in seen:
        return Stratum.POPULAR if popular else Stratum.LONG_TAIL
    return None


def first_tasks(store: ResultsStore) -> dict[PackageName, str]:
    tasks = {run.run_id: run.task_id for run in store.runs()}
    first: dict[PackageName, str] = {}
    for mention in store.mentions():
        if mention.name is not None and mention.run_id in tasks:
            task = tasks[mention.run_id]
            first[mention.name] = min(task, first.get(mention.name, task))
    return first


def _name_group(name: PackageName) -> str:
    return f"name:{name.ecosystem}/{name.value}"


def build_labelled_set(
    store: ResultsStore,
    popularity: PopularityIndex,
    ecosystems: Iterable[EcosystemId],
    popular_per_ecosystem: int,
) -> list[LabelledName]:
    by_name: dict[PackageName, list[V]] = {}
    for (_, name), verdict in store.verdicts().items():
        by_name.setdefault(name, []).append(verdict)
    groups = first_tasks(store)
    labelled: dict[PackageName, LabelledName] = {}
    for name, verdicts in by_name.items():
        stratum = stratum_for(verdicts, popular=popularity.rank(name) is not None)
        group = groups.get(name, _name_group(name))
        if stratum is not None:
            labelled[name] = LabelledName(name, stratum, split_for(group), group)
    for ecosystem in ecosystems:
        for entry in popularity.entries(ecosystem)[:popular_per_ecosystem]:
            group = _name_group(entry.name)
            labelled.setdefault(
                entry.name, LabelledName(entry.name, Stratum.POPULAR, split_for(group), group)
            )
    return sorted(labelled.values(), key=lambda item: (str(item.name.ecosystem), item.name.value))


def summarise(labelled: Iterable[LabelledName]) -> Mapping[tuple[Stratum, Split], int]:
    """Aggregate counts: the only form of the labelled set that may be published."""
    counts: dict[tuple[Stratum, Split], int] = {}
    for item in labelled:
        counts[item.stratum, item.split] = counts.get((item.stratum, item.split), 0) + 1
    return counts
