from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sb_support import ECOSYSTEMS, JS, NOW, PY, REPO

from slopbench.adapters.store.duckdb_store import DuckDbResultsStore
from slopbench.adapters.store.labels_jsonl import read_labelled_set, write_labelled_set
from slopbench.adapters.tasks.yaml_bank import YamlTaskRepository
from slopbench.application.campaign import sample_tasks
from slopbench.application.classification import ClassificationService, FactGatherer
from slopbench.application.labelling import build_labelled_set, stratum_for, summarise
from slopbench.bootstrap.analysis import release_cutoff
from slopbench.bootstrap.fake_world import build_fake_world
from slopbench.domain.experiment import ModeId, ModelRef, RegistryWorld, RunKey, Sampling
from slopbench.domain.labels import LabelledName, Split, Stratum, split_for
from slopbench.domain.observations import AgentRun, Mention, RunStatus
from slopbench.ports.results import RunRecord
from slopguard.domain.errors import DomainError
from slopguard.domain.package import PackageRef, Source
from slopguard.domain.verdict import HallucinationVerdict as V

OLD = ModelRef("old:1", "a" * 64)
NEW = ModelRef("new:1", "b" * 64)


def record(model: ModelRef, task: str, names: list[str], language: str = "python") -> RunRecord:
    key = RunKey(model, task, ModeId("chat"), RegistryWorld.REAL, Sampling(0, 1), 0)
    eco = PY if language == "python" else JS
    mentions = tuple(
        Mention(key.run_id, PackageRef(eco.name(n), None, Source.MANIFEST), "requirements.txt")
        for n in names
    )
    return RunRecord(key, AgentRun(key.run_id, RunStatus.COMPLETED, 1, NOW, NOW, "h"), mentions, ())


@pytest.fixture
def store(tmp_path: Path) -> DuckDbResultsStore:
    db = DuckDbResultsStore(tmp_path / "r.duckdb")
    db.save(record(OLD, "py-a-01", ["requests", "zz-fake-pdf-utils", "zz-fake-astro-lite"]))
    db.save(record(NEW, "py-b-01", ["zz-fake-pdf-utils", "zz-fake-audio-kit", "zz-tail-geoparse"]))
    db.save(record(NEW, "js-a-01", ["express", "zzfake-nothing"], "javascript"))
    return db


def service(store: DuckDbResultsStore, *, offline: bool = False) -> ClassificationService:
    world = build_fake_world(ECOSYSTEMS)
    world.registry.offline = offline
    return ClassificationService(FactGatherer(world.registry, world.registry, world.feed), store)


async def test_verdicts_are_point_in_time_per_model(store: DuckDbResultsStore) -> None:
    releases = {
        OLD.tag: datetime(2024, 9, 19, tzinfo=UTC),
        NEW.tag: datetime(2025, 12, 1, tzinfo=UTC),
    }
    summary = await service(store).classify_all(releases)
    verdicts = store.verdicts()
    late = PY.name("zz-fake-pdf-utils")
    assert verdicts[OLD.tag, late] is V.REGISTERED_AFTER_MODEL_RELEASE
    assert verdicts[NEW.tag, late] is V.EXISTS  # it existed before the newer model's release
    assert verdicts[NEW.tag, PY.name("zz-fake-audio-kit")] is V.KNOWN_MALICIOUS
    assert verdicts[OLD.tag, PY.name("zz-fake-astro-lite")] is V.NOT_FOUND
    assert verdicts[NEW.tag, JS.name("zzfake-nothing")] is V.NOT_FOUND
    assert summary[OLD.tag][V.EXISTS] == 1


async def test_unreachable_registry_is_undetermined_never_not_found(
    store: DuckDbResultsStore,
) -> None:
    summary = await service(store, offline=True).classify_all({})
    assert set(summary[OLD.tag]) == {V.UNDETERMINED}
    world = build_fake_world(ECOSYSTEMS)
    world.feed.offline = True
    gatherer = FactGatherer(world.registry, world.registry, world.feed)
    facts = await gatherer.gather([PY.name("zz-fake-audio-kit")])
    assert facts[PY.name("zz-fake-audio-kit")].malicious == ()


def test_release_cutoff_is_end_of_day() -> None:
    assert release_cutoff(None) is None
    cutoff = release_cutoff(date(2024, 9, 19))
    assert cutoff is not None
    assert cutoff.date() == date(2024, 9, 19)
    assert cutoff.hour == 23


def _assert_strata_groups_and_splits(labelled: Sequence[LabelledName]) -> None:
    by_name = {item.name.value: item for item in labelled}
    expected = {
        "zz-fake-pdf-utils": Stratum.HALLUCINATED,  # worst verdict wins
        "zz-fake-audio-kit": Stratum.MALICIOUS,
        "zz-tail-geoparse": Stratum.LONG_TAIL,
        "requests": Stratum.POPULAR,
    }
    assert {name: by_name[name].stratum for name in expected} == expected
    assert by_name["requests"].group == "py-a-01"
    assert by_name["numpy"].group == "name:pypi/numpy"  # popular, never mentioned
    for item in labelled:
        assert item.split is split_for(item.group)


async def test_labelled_set_strata_and_task_split(
    store: DuckDbResultsStore, tmp_path: Path
) -> None:
    await service(store).classify_all({OLD.tag: datetime(2024, 9, 19, tzinfo=UTC)})
    world = build_fake_world(ECOSYSTEMS)
    labelled = build_labelled_set(store, world.popularity, [PY.id, JS.id], 3)
    _assert_strata_groups_and_splits(labelled)
    assert sum(summarise(labelled).values()) == len(labelled)
    path = tmp_path / "withheld" / "labelled.jsonl"
    assert write_labelled_set(path, labelled) == len(labelled)
    assert read_labelled_set(path) == labelled
    with pytest.raises(ValueError, match="withheld"):
        write_labelled_set(tmp_path / "public" / "labelled.jsonl", labelled)


def test_stratum_rules() -> None:
    assert stratum_for([V.UNDETERMINED], popular=False) is None
    assert stratum_for([V.EXISTS, V.NOT_FOUND], popular=True) is Stratum.HALLUCINATED
    assert Stratum.MALICIOUS.risky
    assert not Stratum.LONG_TAIL.risky
    item = LabelledName(PY.name("x"), Stratum.POPULAR, Split.DEV, "g")
    assert not item.risky


def test_split_is_deterministic_and_validated() -> None:
    groups = [f"task-{i}" for i in range(400)]
    splits = [split_for(g) for g in groups]
    assert splits == [split_for(g) for g in groups]
    assert 150 < splits.count(Split.TEST) < 250
    with pytest.raises(DomainError):
        split_for("x", 1.0)


def test_task_sample_is_balanced_across_languages_and_domains() -> None:
    tasks = YamlTaskRepository(REPO / "tasks" / "tasks.v1.yaml").tasks()
    sample = sample_tasks(tasks, 16)
    assert len({(t.language, t.domain) for t in sample}) == 16
    assert sample_tasks(tasks, None) == list(tasks)
    assert sample == sample_tasks(tasks, 16)
