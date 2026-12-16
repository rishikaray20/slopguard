from datetime import UTC, datetime, timedelta

import pytest

from slopguard.domain.errors import DomainError
from slopguard.domain.names import PYPI, PackageName
from slopguard.domain.package import (
    DirectKind,
    DirectReference,
    PackageRef,
    Source,
    VersionSpec,
    redact_url,
)
from slopguard.domain.registry import (
    DownloadCount,
    MaliciousRecord,
    PackageHistory,
    PopularityEntry,
    RegistrySnapshot,
    Release,
)

NAME = PackageName(PYPI, "demo")
T0 = datetime(2024, 1, 1, tzinfo=UTC)


def test_version_spec_rejects_controls_and_bounds() -> None:
    assert str(VersionSpec(">=1.0")) == ">=1.0"
    for bad in ["", "x" * 257, "1.0\x1b[2J"]:
        with pytest.raises(DomainError):
            VersionSpec(bad)


def test_package_ref_exposes_ecosystem() -> None:
    assert PackageRef(NAME, None, Source.MANIFEST).ecosystem == PYPI


def test_redact_url_removes_credentials() -> None:
    assert redact_url("https://user:tok@host/x") == "https://***@host/x"
    assert redact_url("https://host/x") == "https://host/x"


def test_direct_reference_invariants() -> None:
    ok = DirectReference(PYPI, DirectKind.URL, "https://host/a.whl", Source.MANIFEST)
    assert ok.name is None
    for target in ["", "https://u:p@host/x", "a\x07b"]:
        with pytest.raises(DomainError):
            DirectReference(PYPI, DirectKind.VCS, target, Source.MANIFEST)


def test_history_point_in_time_view_drops_future_releases() -> None:
    history = PackageHistory(
        NAME,
        (Release(T0 + timedelta(days=10), "2.0"), Release(T0, "1.0")),
        maintainer_count=1,
        created_at=T0 - timedelta(days=1),
    )
    assert history.releases[0].version == "1.0"
    past = history.as_of(T0 - timedelta(days=2))
    assert past.release_count == 0
    assert past.first_seen is None
    assert history.age_at(T0 + timedelta(days=4)) == timedelta(days=5)
    assert history.age_at(T0 - timedelta(days=3)) is None


def test_history_requires_aware_times_and_valid_counts() -> None:
    with pytest.raises(DomainError):
        Release(datetime(2024, 1, 1), "1.0")  # noqa: DTZ001 - deliberately naive
    with pytest.raises(DomainError):
        Release(T0, "")
    with pytest.raises(DomainError):
        PackageHistory(NAME, (), maintainer_count=-1)


def test_download_and_popularity_invariants() -> None:
    assert DownloadCount(NAME, 70, 30).weekly == pytest.approx(16.333, rel=1e-3)
    with pytest.raises(DomainError):
        DownloadCount(NAME, -1, 7)
    with pytest.raises(DomainError):
        PopularityEntry(NAME, 0)


def test_malicious_record_sanitises_summary() -> None:
    record = MaliciousRecord("MAL-2024-1", NAME, "evil\x1b[2J text")
    assert record.summary == "evil text"
    with pytest.raises(DomainError):
        MaliciousRecord("MAL\n", NAME)


def test_snapshot_invariants() -> None:
    assert RegistrySnapshot(PYPI, T0, "simple-api", 3).name_count == 3
    with pytest.raises(DomainError):
        RegistrySnapshot(PYPI, T0, "x", -1)
