"""ADR 0004 snapshot invariant: a snapshot that is not complete can confirm a name, never deny it.

The rule lives in ``SnapshotCompleteness.existence``; these properties check it there and
through every snapshot-backed ``KnownNames`` adapter, for arbitrary name sets and queries.
"""

import sqlite3
from collections.abc import Callable, Iterable

from hypothesis import given, settings
from hypothesis import strategies as st
from sg_support import NOW

from slopguard.adapters.memory.fakes import InMemoryKnownNames
from slopguard.adapters.snapshot.store import SqliteNameSnapshot
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.names import NPM, EcosystemId, PackageName
from slopguard.domain.registry import (
    Existence,
    RegistrySnapshot,
    RegistryTotal,
    SnapshotCompleteness,
)
from slopguard.ports.registry import KnownNames

JS, PY = NpmEcosystem(), PyPIEcosystem()
COMPLETE = SnapshotCompleteness.COMPLETE
INCOMPLETE = [c for c in SnapshotCompleteness if c is not COMPLETE]

npm_names = (
    st.from_regex(r"\A(@[a-z0-9-]{1,8}/)?[a-z0-9-][a-z0-9._-]{0,16}\Z")
    .filter(JS.is_valid)
    .map(JS.name)
)
pypi_names = st.from_regex(r"\A[A-Za-z0-9][A-Za-z0-9._-]{0,16}\Z").filter(PY.is_valid).map(PY.name)
any_names = st.one_of(npm_names, pypi_names)


def _sqlite(names: Iterable[PackageName], level: SnapshotCompleteness) -> KnownNames:
    store = SqliteNameSnapshot(sqlite3.connect(":memory:"))
    by_ecosystem: dict[EcosystemId, list[PackageName]] = {}
    for name in names:
        by_ecosystem.setdefault(name.ecosystem, []).append(name)
    for ecosystem in {NPM, PY.id} | set(by_ecosystem):
        listed = by_ecosystem.get(ecosystem, [])
        snapshot = RegistrySnapshot(ecosystem, NOW, "seeds", len(listed), completeness=level)
        store.replace(snapshot, listed)
    return store


def _memory(names: Iterable[PackageName], level: SnapshotCompleteness) -> KnownNames:
    return InMemoryKnownNames(frozenset(names), {NPM: level, PY.id: level})


ADAPTERS: list[Callable[[Iterable[PackageName], SnapshotCompleteness], KnownNames]] = [
    _memory,
    _sqlite,
]


@given(level=st.sampled_from(SnapshotCompleteness), listed=st.booleans())
def test_only_a_complete_snapshot_can_answer_not_found(
    level: SnapshotCompleteness, *, listed: bool
) -> None:
    answer = level.existence(listed=listed)
    if listed:
        assert answer is Existence.EXISTS
    elif level is COMPLETE:
        assert answer is Existence.NOT_FOUND
    else:
        assert answer is Existence.UNKNOWN


@settings(max_examples=60, deadline=None)
@given(
    adapter=st.sampled_from(ADAPTERS),
    level=st.sampled_from(INCOMPLETE),
    listed=st.frozensets(any_names, max_size=12),
    queries=st.lists(any_names, max_size=12),
)
def test_incomplete_snapshot_adapters_confirm_but_never_deny(
    adapter: Callable[[Iterable[PackageName], SnapshotCompleteness], KnownNames],
    level: SnapshotCompleteness,
    listed: frozenset[PackageName],
    queries: list[PackageName],
) -> None:
    known = adapter(listed, level)
    for name in [*queries, *listed]:
        answer = known.existence(name)
        assert answer is not Existence.NOT_FOUND
        assert (answer is Existence.EXISTS) == (name in listed)


@settings(max_examples=60, deadline=None)
@given(
    adapter=st.sampled_from(ADAPTERS),
    listed=st.frozensets(any_names, max_size=12),
    queries=st.lists(any_names, max_size=12),
)
def test_complete_snapshot_adapters_agree_with_membership(
    adapter: Callable[[Iterable[PackageName], SnapshotCompleteness], KnownNames],
    listed: frozenset[PackageName],
    queries: list[PackageName],
) -> None:
    known = adapter(listed, COMPLETE)
    for name in queries:
        expected = Existence.EXISTS if name in listed else Existence.NOT_FOUND
        assert known.existence(name) is expected


@given(st.integers(0, 10**8), st.integers(1, 10**8))
def test_coverage_share_is_a_bounded_ratio(names: int, total: int) -> None:
    snapshot = RegistrySnapshot(NPM, NOW, "seeds", names, total=RegistryTotal(total, "doc_count"))
    share = snapshot.coverage_share
    assert share is not None
    assert 0.0 <= share <= 1.0
    assert share == min(1.0, names / total)
