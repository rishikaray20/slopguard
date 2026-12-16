"""The wrapper reads the project an install really acts on (second verification round)."""

import json
from pathlib import Path

from slopguard.adapters.commands.project import (
    SETUP_PY_ISSUE,
    WORKSPACE_ISSUE,
    implicit_files,
    local_project_files,
)
from slopguard.domain.ecosystem import PyPIEcosystem
from slopguard.domain.package import DirectKind, DirectReference, Source

NPM_FILES = ("package.json", "npm-shrinkwrap.json", "package-lock.json")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_the_nearest_ancestor_project_is_read(tmp_path: Path) -> None:
    _write(tmp_path / "package.json", "{}")
    _write(tmp_path / "npm-shrinkwrap.json", "{}")
    (tmp_path / "sub").mkdir()
    found = implicit_files(NPM_FILES, tmp_path / "sub")
    assert [Path(p).name for p in found.paths] == ["package.json", "npm-shrinkwrap.json"]
    assert found.issues == ()


def test_no_project_reads_nothing(tmp_path: Path) -> None:
    assert implicit_files(NPM_FILES, tmp_path).paths == ()
    assert implicit_files((), tmp_path).paths == ()


def test_workspaces_need_a_lockfile(tmp_path: Path) -> None:
    _write(tmp_path / "package.json", json.dumps({"workspaces": ["pkgs/*"]}))
    assert [i.message for i in implicit_files(NPM_FILES, tmp_path).issues] == [WORKSPACE_ISSUE]
    _write(tmp_path / "package-lock.json", "{}")
    assert implicit_files(NPM_FILES, tmp_path).issues == ()


def test_uv_and_pnpm_workspaces_are_recognised(tmp_path: Path) -> None:
    _write(tmp_path / "uv" / "pyproject.toml", '[tool.uv.workspace]\nmembers = ["p/*"]\n')
    uv = implicit_files(("pyproject.toml", "uv.lock"), tmp_path / "uv")
    assert uv.issues
    _write(tmp_path / "pn" / "package.json", "{}")
    _write(tmp_path / "pn" / "pnpm-workspace.yaml", "packages: []\n")
    assert implicit_files(("package.json", "pnpm-lock.yaml"), tmp_path / "pn").issues


def test_a_broken_root_manifest_is_not_a_workspace(tmp_path: Path) -> None:
    _write(tmp_path / "package.json", "[" * 100_000)
    _write(tmp_path / "pyproject.toml", "not = [toml")
    assert implicit_files(NPM_FILES, tmp_path).issues == ()


def _local(target: str) -> DirectReference:
    return DirectReference(PyPIEcosystem().id, DirectKind.PATH, target, Source.INSTALL_COMMAND)


def test_a_local_project_contributes_its_manifest(tmp_path: Path) -> None:
    _write(tmp_path / "lib" / "pyproject.toml", "[project]\n")
    _write(tmp_path / "old" / "setup.py", "")
    found = local_project_files([_local("lib"), _local("old"), _local("missing")], tmp_path)
    assert [Path(p).parent.name for p in found.paths] == ["lib"]
    assert [i.message for i in found.issues] == [SETUP_PY_ISSUE]
