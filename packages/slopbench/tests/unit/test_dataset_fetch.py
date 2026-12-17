"""``dataset-pin`` and ``dataset-fetch``: pinned sizes and sha256, GitHub redirects (ADR 0011).

HTTP is served by respx in the shape recorded in docs/verification/github-release-downloads.md:
github.com answers 302 to release-assets.githubusercontent.com with a signed query.
"""

import json
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
import respx
from sb_support import REPO

from slopbench.application.dataset_pins import (
    BUNDLE_FILES,
    PinnedFile,
    check_file,
    parse_pins,
    pin_entry,
    pinned_release,
    with_release,
)
from slopbench.bootstrap.dataset import download_dataset, load_pins, pin_bundle, redirect_policy
from slopbench.interfaces import cli
from slopguard.adapters.http.fetcher import TRANSPORT_LOGGERS

BASE = "https://github.com/owner/slopguard/releases/download/dataset-full-v1/"
BLOB = "https://release-assets.githubusercontent.com/github-production-release-asset/7"
SIGNED = "sig=zz-not-a-signature&jwt=zz-not-a-jwt"
CONTACT = "tests@example.invalid"
BUNDLE = {name: f"{name} content\n".encode() for name in BUNDLE_FILES}


@pytest.fixture(autouse=True)
def _transport_loggers_unset() -> Iterator[None]:
    """Each test starts with chatty transport loggers, so only the code under test quiets them."""
    loggers = [logging.getLogger(name) for name in TRANSPORT_LOGGERS]
    levels = [logger.level for logger in loggers]
    for logger in loggers:
        logger.setLevel(logging.NOTSET)
    yield
    for logger, level in zip(loggers, levels, strict=True):
        logger.setLevel(level)


def _bundle(tmp_path: Path) -> Path:
    folder = tmp_path / "dataset" / "full"
    folder.mkdir(parents=True)
    for name, body in BUNDLE.items():
        (folder / name).write_bytes(body)
    return folder


def _pins(tmp_path: Path, base_url: str = BASE) -> Path:
    pins = tmp_path / "pins.json"
    assert pin_bundle(_bundle(tmp_path), base_url, pins) == "full"
    return pins


def _logged(caplog: pytest.LogCaptureFixture) -> str:
    """Every captured record with its extra fields (where a URL would hide)."""
    return caplog.text + "".join(str(vars(record)) for record in caplog.records)


def _serve(bodies: dict[str, bytes], blob_host: str = BLOB) -> None:
    for index, (name, body) in enumerate(sorted(bodies.items())):
        location = f"{blob_host}/{index}-uuid?{SIGNED}"
        respx.get(BASE + name).respond(302, headers={"Location": location})
        respx.get(f"{blob_host}/{index}-uuid").respond(200, content=body)


def test_the_committed_pins_file_is_valid_and_refuses_until_a_release_is_pinned() -> None:
    pins = load_pins(REPO / "config" / "dataset-pins.json")
    assert pins == {}
    with pytest.raises(ValueError, match="no dataset release is pinned yet"):
        pinned_release(pins, "full")


def test_dataset_pin_writes_an_entry_for_every_bundle_file(tmp_path: Path) -> None:
    pins = _pins(tmp_path)
    document = json.loads(pins.read_text("utf-8"))
    assert document["releases"]["full"] == pin_entry(BASE, BUNDLE)
    (release,) = parse_pins(document).values()
    assert [f.name for f in release.files] == list(BUNDLE_FILES)
    assert pinned_release(load_pins(pins), "full") == release
    with pytest.raises(ValueError, match="'other' is not pinned"):
        pinned_release(load_pins(pins), "other")


@respx.mock
async def test_a_github_release_is_fetched_through_its_redirect(tmp_path: Path) -> None:
    _serve(BUNDLE)
    assert await download_dataset(_pins(tmp_path), "full", CONTACT) == BUNDLE


@respx.mock
async def test_a_changed_file_of_the_same_size_fails_the_checksum(tmp_path: Path) -> None:
    pins = _pins(tmp_path)
    _serve({**BUNDLE, "report.md": b"report.md CONTENT\n"})
    with pytest.raises(ValueError, match=r"report\.md: sha256 does not match"):
        await download_dataset(pins, "full", CONTACT)


@respx.mock
async def test_a_file_of_another_size_is_refused(tmp_path: Path) -> None:
    pins = _pins(tmp_path)
    _serve({**BUNDLE, "metrics.json": b"{}"})
    with pytest.raises(ValueError, match="2 bytes, but the pin says"):
        await download_dataset(pins, "full", CONTACT)


@respx.mock
async def test_a_redirect_to_an_unlisted_host_is_refused_without_leaking_the_query(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    pins = _pins(tmp_path)
    _serve(BUNDLE, blob_host="https://objects.githubusercontent.com/github-production-release")
    with caplog.at_level(logging.DEBUG), pytest.raises(ValueError, match="another host") as err:
        await download_dataset(pins, "full", CONTACT)
    assert str(err.value).startswith("download failed: refused redirect from github.com")
    assert "zz-not" not in str(err.value)
    assert "zz-not" not in _logged(caplog)


@respx.mock
async def test_a_good_download_logs_no_signed_query(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    pins = _pins(tmp_path)
    _serve(BUNDLE)
    with caplog.at_level(logging.DEBUG):
        await download_dataset(pins, "full", CONTACT)
    assert f"'to': '{BLOB}/0-uuid'" in _logged(caplog)  # scheme, host and path only
    assert "zz-not" not in _logged(caplog)


@respx.mock
async def test_a_wrong_tag_is_reported_as_such(tmp_path: Path) -> None:
    pins = _pins(tmp_path)
    respx.get(BASE + BUNDLE_FILES[0]).respond(404, text="Not Found")
    with pytest.raises(ValueError, match=r"HTTP 404 .wrong tag or asset name"):
        await download_dataset(pins, "full", CONTACT)


@respx.mock
async def test_any_other_source_may_redirect_only_to_itself(tmp_path: Path) -> None:
    mirror = "https://data.example.invalid/full/"
    pins = _pins(tmp_path, mirror)
    respx.get(mirror + BUNDLE_FILES[0]).respond(302, headers={"Location": f"{BLOB}/0?{SIGNED}"})
    with pytest.raises(ValueError, match="another host"):
        await download_dataset(pins, "full", CONTACT)


def test_redirect_policy_per_source() -> None:
    github = redirect_policy(BASE)
    assert github.allowed_hosts == frozenset({"release-assets.githubusercontent.com"})
    assert github.max_redirects == 3
    assert redirect_policy("https://data.example.invalid/x/").allowed_hosts == frozenset()
    for shape in (
        "https://github.com/owner/slopguard/releases/latest/download/",
        "https://github.com/owner/slopguard/",
    ):
        with pytest.raises(ValueError, match="pinned tag"):
            redirect_policy(shape)


@pytest.mark.parametrize(
    "document",
    [
        [],
        {"schema_version": 2, "releases": {}},
        {"schema_version": 1},
        {"schema_version": 1, "releases": {"full": []}},
        {"schema_version": 1, "releases": {"../x": {"base_url": BASE, "files": {}}}},
        {"schema_version": 1, "releases": {"full": {"base_url": BASE, "files": {}}}},
    ],
)
def test_malformed_pins_are_refused(document: object) -> None:
    with pytest.raises(ValueError, match="dataset pins"):
        parse_pins(document)


def test_a_missing_or_malformed_file_entry_is_refused() -> None:
    entry = pin_entry(BASE, BUNDLE)
    files = entry["files"]
    assert isinstance(files, dict)
    broken: list[dict[str, object]] = [
        {k: v for k, v in files.items() if k != "report.md"},
        {**files, "report.md": {"sha256": "0" * 63, "bytes": 1}},
        {**files, "report.md": {"sha256": "0" * 64, "bytes": True}},
        {**files, "report.md": {"sha256": "0" * 64, "bytes": -1}},
        {k: v for k, v in files.items() if k != "report.md"} | {"evil.sh": files["report.md"]},
    ]
    for table in broken:
        with pytest.raises(ValueError, match="dataset pins"):
            parse_pins({"schema_version": 1, "releases": {"full": {**entry, "files": table}}})


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/o/r/releases/download/t/",
        "https://user:pw@example.invalid/x/",  # pragma: allowlist secret
        "https://example.invalid/x/?sig=1",
        "https://example.invalid/x",
    ],
)
def test_a_base_url_must_be_a_plain_https_directory(url: str) -> None:
    with pytest.raises(ValueError, match="base_url"):
        pin_entry(url, BUNDLE)


def test_a_bundle_must_hold_exactly_the_public_files(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="exactly"):
        pin_entry(BASE, {**BUNDLE, "extra.sh": b""})
    folder = _bundle(tmp_path)
    (folder / "extra.sh").write_bytes(b"#!/bin/sh\n")
    with pytest.raises(ValueError, match="exactly"):
        pin_bundle(folder, BASE, tmp_path / "pins.json")


def test_pinning_replaces_one_release_and_keeps_the_others(tmp_path: Path) -> None:
    pins = _pins(tmp_path)
    document = json.loads(pins.read_text("utf-8"))
    updated = with_release(document, "smoke", pin_entry(BASE, BUNDLE))
    assert sorted(updated["releases"]) == ["full", "smoke"]  # type: ignore[call-overload]
    with pytest.raises(ValueError, match="dataset pins"):
        with_release({"schema_version": 9}, "full", pin_entry(BASE, BUNDLE))
    pins.write_text("[]", "utf-8")
    with pytest.raises(ValueError, match="not a pins document"):
        pin_bundle(_bundle(tmp_path / "again"), BASE, pins)


def test_check_file_compares_size_before_digest() -> None:
    pin = PinnedFile("report.md", "0" * 64, 3)
    with pytest.raises(ValueError, match="bytes"):
        check_file(pin, b"four")
    with pytest.raises(ValueError, match="sha256"):
        check_file(pin, b"abc")


def test_a_missing_pins_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no dataset pins file"):
        load_pins(tmp_path / "absent.json")


def test_cli_pin_then_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pins, dest = tmp_path / "pins.json", tmp_path / "out"
    argv = ["dataset-pin", "--bundle", str(_bundle(tmp_path)), "--base-url", BASE]
    assert cli.main([*argv, "--pins", str(pins), "--name", "v1"]) == 0
    assert json.loads(capsys.readouterr().out)["pinned"] == "v1"
    fetch = ["dataset-fetch", "--release", "v1", "--pins", str(pins), "--dest", str(dest)]
    monkeypatch.delenv("SLOPGUARD_CONTACT", raising=False)
    assert cli.main(fetch) == 2
    assert "SLOPGUARD_CONTACT" in capsys.readouterr().err
    monkeypatch.setenv("SLOPGUARD_CONTACT", CONTACT)
    with respx.mock:
        _serve(BUNDLE)
        assert cli.main(fetch) == 0
    written = json.loads(capsys.readouterr().out)["files"]
    assert sorted(Path(p).name for p in written) == sorted(BUNDLE_FILES)
    assert (dest / "report.md").read_bytes() == BUNDLE["report.md"]


def test_cli_fetch_refuses_while_nothing_is_pinned(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SLOPGUARD_CONTACT", CONTACT)
    pins = REPO / "config" / "dataset-pins.json"
    argv = ["dataset-fetch", "--release", "full", "--pins", str(pins), "--dest", "unused"]
    assert cli.main(argv) == 2
    assert "nothing to fetch" in capsys.readouterr().err
