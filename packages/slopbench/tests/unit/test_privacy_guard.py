"""Name-level data goes only strictly inside withheld/ or disclosures/drafts/.

Never to the committed README there, nor to a bare file named like the directory.
"""

import subprocess
from pathlib import Path

import pytest

from slopbench.adapters.privacy import DRAFTS, WITHHELD, is_private_location, require_private


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / ".git").mkdir()
    return tmp_path


@pytest.mark.parametrize(
    ("relative", "private"),
    [
        ("withheld/names.jsonl", True),
        ("withheld/fake/x/labels.jsonl", True),
        ("withheld/README.md", False),
        ("withheld", False),
        ("withheld/fake/README.md", True),
        ("results/withheld/x.jsonl", False),
    ],
)
def test_withheld_rule(repo: Path, relative: str, *, private: bool) -> None:
    assert is_private_location(repo / relative, WITHHELD) is private


def test_drafts_readme_is_public(repo: Path) -> None:
    assert not is_private_location(repo / "disclosures" / "drafts" / "README.md", DRAFTS)
    assert is_private_location(repo / "disclosures" / "drafts" / "a.json", DRAFTS)
    with pytest.raises(ValueError, match="refusing"):
        require_private(repo / "withheld" / "README.md", WITHHELD)


def test_the_rule_matches_what_git_ignores() -> None:
    """Every path the guard calls private is ignored by this repository's .gitignore."""
    root = Path(__file__).resolve().parents[4]
    if not (root / ".git").exists():  # pragma: no cover - only outside a checkout
        pytest.skip("not a git checkout")
    for relative in ("withheld/a.jsonl", "withheld/x/README.md", "disclosures/drafts/a.json"):
        assert is_private_location(root / relative, DRAFTS)
        probe = subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["git", "-C", str(root), "check-ignore", "-q", relative],  # noqa: S607
            check=False,
        )
        assert probe.returncode == 0, relative
