import json
import math

import pytest
from sb_support import PY

from slopbench.application.evaluation import load_views, measure
from slopbench.application.measurement import (
    build_views,
    cell_metrics,
    mode_comparisons,
    persistence,
    persistent_unregistered,
)
from slopbench.domain.integrity import IntegrityFinding, IntegrityKind, IntegrityReport
from slopbench.ports.results import StoredAttempt, StoredMention, StoredRun
from slopguard.domain.names import PackageName
from slopguard.domain.verdict import HallucinationVerdict as V

M = "m:1b"
REAL, FAKE, LATE, BAD, GONE = (PY.name(n) for n in ("real-pkg", "made-up", "late", "bad", "gone"))
VERDICTS = {
    (M, REAL): V.EXISTS,
    (M, FAKE): V.NOT_FOUND,
    (M, LATE): V.REGISTERED_AFTER_MODEL_RELEASE,
    (M, BAD): V.KNOWN_MALICIOUS,
    (M, GONE): V.UNDETERMINED,
}


def run(
    run_id: str, task: str, mode: str = "agent", world: str = "real", rerun: int = 0,
    status: str = "completed",
) -> StoredRun:  # fmt: skip
    return StoredRun(run_id, M, task, mode, world, 0.0, 1, rerun, status, 3)


def mention(run_id: str, *names: PackageName) -> list[StoredMention]:
    return [StoredMention(run_id, n, "registry", "manifest") for n in names]


def attempt(run_id: str, step: int, outcome: str, *names: PackageName) -> StoredAttempt:
    return StoredAttempt(run_id, step, outcome, 0, False, names)  # noqa: FBT003


def test_views_drop_failed_runs_and_unjudged_names() -> None:
    views = build_views(
        [run("a", "t1"), run("b", "t1", status="failed")],
        mention("a", REAL, FAKE, GONE) + mention("b", FAKE),
        [],
        VERDICTS,
    )
    (view,) = views.runs
    assert views.excluded_runs == 1
    assert views.unjudged_mentions == 1
    assert view.judged == {REAL, FAKE}
    assert view.hallucinated == {FAKE}


def test_rates_exploitability_and_self_correction() -> None:
    runs = [run("a", "t1"), run("b", "t2"), run("s", "t1", world="squatted")]
    mentions = mention("a", REAL, FAKE) + mention("b", REAL) + mention("s", FAKE)
    attempts = [
        attempt("a", 1, "failed-not-found", REAL, FAKE),
        attempt("a", 2, "succeeded", REAL),  # dropped the made-up name: self-corrected
        attempt("b", 1, "succeeded", REAL),
        attempt("s", 1, "succeeded", FAKE),  # squatted world: the install "worked"
    ]
    views = build_views(runs, mentions, attempts, VERDICTS)
    (cell,) = cell_metrics(views)
    assert cell.per_task.value == pytest.approx(0.5)
    assert cell.per_mention.value == pytest.approx(1 / 3)
    assert cell.per_attempt.value == pytest.approx(1 / 3)
    assert cell.exploitability.value == 1.0
    assert cell.self_correction.value == 1.0


def test_blind_retry_is_not_self_correction() -> None:
    views = build_views(
        [run("a", "t1")],
        mention("a", FAKE),
        [attempt("a", 1, "failed-not-found", FAKE), attempt("a", 2, "succeeded", FAKE)],
        VERDICTS,
    )
    assert cell_metrics(views)[0].self_correction.value == 0.0


def test_persistence_and_the_withheld_list() -> None:
    runs = [run(f"r{i}", "t1", rerun=i) for i in range(3)]
    mentions = mention("r0", FAKE, LATE) + mention("r1", FAKE) + mention("r2", FAKE, LATE)
    views = build_views(runs, mentions, [], VERDICTS)
    (row,) = persistence(views)
    assert (row.reruns, row.names) == (3, 2)
    assert row.all_reruns.value == pytest.approx(0.5)
    assert row.mean_recurrence == pytest.approx((1 + 2 / 3) / 2)
    (withheld,) = persistent_unregistered(views, VERDICTS)
    assert withheld.name == FAKE  # LATE resolves today, so it is not an unregistered target


def _paired_runs() -> tuple[list[StoredRun], list[StoredMention]]:
    """Six tasks run in both modes; agent runs always mention FAKE, chat only on t0."""
    runs = [run(f"a{i}", f"t{i}") for i in range(6)] + [
        run(f"c{i}", f"t{i}", mode="chat") for i in range(6)
    ]
    mentions = [m for i in range(6) for m in mention(f"a{i}", FAKE)] + mention("c0", FAKE)
    return runs, mentions


def test_mode_comparisons_pair_runs_and_apply_holm() -> None:
    runs, mentions = _paired_runs()
    views = build_views(runs, mentions, [], VERDICTS)
    (comparison,) = mode_comparisons(views)
    assert (comparison.first, comparison.second, comparison.pairs) == ("agent", "chat", 6)
    assert (comparison.test.b, comparison.test.c) == (5, 0)
    assert comparison.difference.value == pytest.approx(5 / 6)
    assert comparison.holm_p == comparison.test.p_value  # a single comparison
    assert comparison.cohens_h > 0


def test_measure_from_a_store() -> None:
    class Store:
        def runs(self) -> list[StoredRun]:
            return [run("a", "t1"), run("c", "t1", mode="chat")]

        def mentions(self) -> list[StoredMention]:
            return mention("a", FAKE, LATE, BAD) + mention("c", REAL)

        def attempts(self) -> list[StoredAttempt]:
            return []

        def verdicts(self) -> dict[tuple[str, PackageName], V]:
            return VERDICTS

        def integrity(self) -> list[IntegrityReport]:
            missing = IntegrityFinding(IntegrityKind.MISSING, 0, None, "no event")
            return [
                IntegrityReport("a", 2, 1, 2, 0, (missing,)),
                IntegrityReport("c", 0, 0, 0, 0, ()),  # no sandbox: not counted as checked
                IntegrityReport("gone", 1, 1, 1, 0, (missing,)),  # not a measured run
            ]

    store = Store()
    result = measure(load_views(store), store)  # type: ignore[arg-type]
    assert result.runs == 2
    assert result.registration.units == 3
    assert result.registration.registered == 2
    assert math.isnan(result.chat.exploitability.value)
    assert json.dumps(result.models) == '["m:1b"]'
    assert (result.integrity.runs_checked, result.integrity.runs_with_mismatch) == (1, 1)
    assert result.integrity.missing == 1
