"""Second review round: install commands that used to slip past the wrapper unchecked."""

from collections.abc import Sequence
from pathlib import Path

import pytest

from slopguard.adapters.commands.index_config import index_overrides
from slopguard.adapters.commands.npm_command import NpmCommandParser
from slopguard.adapters.commands.passthrough import is_known_safe
from slopguard.adapters.commands.pip_command import PipCommandParser
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.package import PackageRef
from slopguard.interfaces import cli
from slopguard.ports.parsing import InstallRequest

PY, JS = PyPIEcosystem(), NpmEcosystem()
PIP, NPMP = PipCommandParser(PY), NpmCommandParser(JS, PY)


def parse(argv: list[str]) -> InstallRequest:
    request = PIP.parse(argv) or NPMP.parse(argv)
    assert request is not None, argv
    return request


def names(argv: list[str]) -> list[str]:
    return [r.name.value for r in parse(argv).requirements if isinstance(r, PackageRef)]


@pytest.mark.parametrize(
    "argv",
    [
        ["pip", "-v", "install", "x"],
        ["pip", "--isolated", "install", "x"],
        ["python", "-m", "pip", "-q", "install", "x"],
        ["uv", "-v", "add", "x"],
        ["uv", "--no-cache", "pip", "install", "x"],
        ["uv", "pip", "-q", "install", "x"],
        ["pip", "install", "--", "x"],
        ["uv", "add", "--", "x"],
        ["npm", "install", "--", "x"],
        ["npm", "--prefix", "p", "install", "x"],
        ["pnpm", "add", "-w", "x"],
        ["yarn", "add", "-C", "x"],
        ["npm", "install", "-p", "x"],
        ["uv", "add", "--editable", "x"],
        ["uv", "add", "--script", "s.py", "x"],
        ["uv", "add", "--no-binary", "x"],
        ["pnpm", "dlx", "-c", "x"],
        ["pnpx", "-c", "x"],
        ["pip", "install", "--no-dep", "x"],
        ["uv", "pip", "install", "--requirements", "r.txt", "x"],
        ["npx", "-w", "ws", "x"],
        ["npx", "-C", "dir", "x"],
        ["uv", "add", "-c", "constraints.txt", "x"],
    ],
    ids=" ".join,
)
def test_the_installed_name_is_always_seen(argv: list[str]) -> None:
    assert names(argv) == ["x"]


@pytest.mark.parametrize(
    "argv",
    [
        ["pip", "install", "--extra", "https://evil.example/simple", "x"],
        ["pip", "install", "--extra-index=https://evil.example/simple", "x"],
        ["pip", "install", "--find=https://evil.example/links", "x"],
        ["pip", "install", "--inde=https://evil.example", "x"],
        ["pip", "install", "--no-such-option", "x"],
        ["pip", "install", "--script", "s.py", "x"],
        ["uv", "--config-file", "evil.toml", "add", "x"],
        ["uv", "pip", "install", "--config-file", "evil.toml", "x"],
        ["npm", "install", "--@evil:registry=https://evil.example", "@evil/pkg"],
        ["npm", "install", "--userconfig", "evil.npmrc", "x"],
        ["npm", "install", "--regis=https://evil.example", "x"],
        ["npx", "--zz-unknown", "bash", "x"],
        ["npm", "exec", "--node-options", "y", "x"],
        ["npx", "-c", "eslint ."],
        ["npm", "install", "lodash", "-registry=https://evil.example/"],
        ["npm", "install", "lodash", "-reg", "https://evil.example/"],
        ["pnpm", "add", "lodash", "-userconfig=evil.npmrc"],
        ["npm", "install", "--prefix", "d"],
        ["npm", "i", "-C", "d"],
        ["pnpm", "install", "--dir", "d"],
        ["uv", "--directory", "d", "pip", "install", "-r", "requirements.txt"],
        ["uv", "add", "--project", "../proj", "anyio"],
    ],
    ids=" ".join,
)
def test_overrides_and_unknown_options_are_issues(argv: list[str]) -> None:
    assert parse(argv).issues


@pytest.mark.parametrize(
    "argv",
    [
        ["pnpm", "-C", "dir", "add", "x"],
        ["pnpm", "-C", "d", "install"],
        ["yarn", "--cwd", "d", "install"],
    ],
    ids=" ".join,
)
def test_undocumented_options_before_the_verb_leave_the_command_unparsed(argv: list[str]) -> None:
    # Not in the docs-derived tables: the verb cannot be found, so the wrapper refuses it.
    assert NPMP.parse(argv) is None


def test_dependency_groups_and_project_installs_read_the_project() -> None:
    assert parse(["pip", "install", "--group", "dev"]).manifest_files == ("pyproject.toml",)
    group = parse(["uv", "pip", "install", "--group", "sub/pyproject.toml:dev"])
    assert group.manifest_files == ("sub/pyproject.toml",)
    assert parse(["uv", "pip", "install", "--requirements", "r.txt"]).manifest_files == ("r.txt",)
    assert parse(["uv", "add", "x"]).optional_manifests == ("pyproject.toml", "uv.lock")
    npm_project = ("package.json", "npm-shrinkwrap.json", "package-lock.json")
    assert parse(["npm", "install", "x"]).optional_manifests == npm_project
    assert parse(["uv", "add"]).optional_manifests == ()  # a usage error: nothing is synced
    assert parse(["yarn", "add", "x"]).optional_manifests == ("package.json", "yarn.lock")
    assert parse(["npm", "install", "-g", "x"]).optional_manifests == ()


def test_combined_short_flags_are_expanded() -> None:
    assert parse(["pip", "install", "-Ur", "req.txt"]).manifest_files == ("req.txt",)
    assert parse(["pip", "install", "-qrreq.txt"]).manifest_files == ("req.txt",)
    assert names(["pip", "install", "--", "-Ur"]) == []  # an invalid name after "--", not flags
    assert parse(["pip", "install", "-1x", "x-y"]).issues  # "-1" is not a pip option


@pytest.mark.parametrize(
    "argv",
    [
        ["npm", "install", "--reg", "https://evil.example", "x"],
        ["npm", "ci", "--registry=https://evil.example"],
        ["npm", "install", "--registry", "https://evil.example"],
        ["pip", "install", "--find-links", "d", "x"],
    ],
    ids=" ".join,
)
def test_custom_registries_are_issues(argv: list[str]) -> None:
    assert parse(argv).issues


@pytest.mark.parametrize(
    "argv",
    [
        ["pip", "-v", "install", "x"],
        ["pnpm", "-v", "add", "x"],
        ["uv", "version", "--bump", "minor"],
        ["npm", "config", "set", "registry", "https://evil.example"],
        ["pip", "config", "set", "global.index-url", "https://evil.example"],
        ["npm", "get", "registry"],
        ["pip", "--version", "install", "x"],
    ],
    ids=" ".join,
)
def test_info_flags_and_config_verbs_are_not_waved_through(argv: list[str]) -> None:
    assert not is_known_safe(argv)


def _recorder(monkeypatch: pytest.MonkeyPatch) -> list[Sequence[str]]:
    ran: list[Sequence[str]] = []

    def fake(argv: Sequence[str]) -> int:
        ran.append(argv)
        return 0

    monkeypatch.setattr(cli, "run_real_installer", fake)
    return ran


@pytest.mark.parametrize(
    "argv",
    [
        ["pip", "install", "-r", "https://evil.example/r.txt"],
        ["pip", "install", "-r", "missing.txt"],
        ["pip", "install", "-r", "."],
        ["pip", "install", "-r", "nested.txt"],
    ],
    ids=" ".join,
)
def test_the_wrapper_refuses_what_it_cannot_check(
    argv: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "nested.txt").write_text("-r other.txt\n", encoding="utf-8")
    ran = _recorder(monkeypatch)
    assert cli.main(["--offline", *argv]) == cli.ERROR
    assert ran == []
    err = capsys.readouterr().err
    assert "was not run" in err or "could not be checked" in err


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_environment_overrides_are_found(tmp_path: Path) -> None:
    def found(tool: str, env: dict[str, str]) -> int:
        return len(index_overrides(tool, env=env, cwd=tmp_path, home=tmp_path))

    assert found("pip", {"PIP_INDEX_URL": "https://evil.example/simple"}) == 1
    assert found("pip", {"PIP_INDEX_URL": "https://pypi.org/simple/"}) == 0
    assert found("uv", {"UV_DEFAULT_INDEX": "https://evil.example"}) == 1
    assert found("npm", {"npm_config_registry": "https://evil.example"}) == 1
    assert found("npm", {"NPM_CONFIG_@ACME:REGISTRY": "https://evil.example"}) == 1
    assert found("yarn", {"YARN_NPM_REGISTRY_SERVER": "https://evil.example"}) == 1
    assert found("npm", {"npm_config_registry": "https://registry.npmjs.org/"}) == 0


@pytest.mark.parametrize(
    ("tool", "relative", "text"),
    [
        ("pip", ".config/pip/pip.conf", "[global]\nindex-url = https://evil.example/simple\n"),
        ("pip", ".config/pip/pip.conf", "[install]\nINDEX_URL = https://evil.example/simple\n"),
        ("pip", ".config/pip/pip.conf", "[global]\n--extra_index_url = https://e.example\n"),
        (
            "pip",
            ".config/pip/pip.conf",
            "[global]\nextra-index-url = https://pypi.org/simple\n    https://evil.example\n",
        ),
        ("pip", ".config/pip/pip.conf", "not an ini file\n"),
        ("uv", "proj/uv.toml", 'index = [{ name = "e", url = "https://evil.example" }]\n'),
        ("uv", "proj/uv.toml", '[[ index ]]\nurl = "https://evil.example"\n'),
        ("uv", "proj/uv.toml", '[pip]\nindex-url = "https://evil.example"\n'),
        ("uv", "proj/pyproject.toml", '[[tool.uv.index]]\nurl = "https://evil.example"\n'),
        ("npm", "proj/.npmrc", '"@evil:registry"=https://evil.example/\n'),
        ("yarn", "proj/.yarnrc", '"@evil:registry" "https://evil.example/"\n'),
        ("uv", "proj/uv.toml", '[[index]]\nurl = "https://evil.example"\n'),
        ("uv", "proj/pyproject.toml", '[tool.uv]\nextra-index-url = ["https://e.example"]\n'),
        ("npm", "proj/.npmrc", "@acme:registry=https://evil.example\n"),
        ("yarn", "proj/.yarnrc.yml", 'npmRegistryServer: "https://evil.example"\n'),
    ],
)
def test_config_file_overrides_are_found(
    tool: str, relative: str, text: str, tmp_path: Path
) -> None:
    _write(tmp_path / relative, text)
    cwd = tmp_path / "proj"
    cwd.mkdir(exist_ok=True)
    assert len(index_overrides(tool, env={}, cwd=cwd, home=tmp_path)) == 1


def test_default_registries_in_config_are_fine(tmp_path: Path) -> None:
    _write(tmp_path / ".npmrc", "registry=https://registry.npmjs.org/\nsave-exact=true\n")
    assert index_overrides("npm", env={}, cwd=tmp_path, home=tmp_path) == ()
    _write(tmp_path / ".config/pip/pip.conf", "[global]\ntimeout = 60\n")
    assert index_overrides("pip", env={}, cwd=tmp_path, home=tmp_path) == ()
    _write(tmp_path / "pyproject.toml", '[project]\nname = "x"\n[tool.ruff]\nline-length = 1\n')
    _write(tmp_path / "uv.toml", '[[index]]\nurl = "https://pypi.org/simple"\ndefault = true\n')
    assert index_overrides("uv", env={}, cwd=tmp_path, home=tmp_path / "h") == ()


def test_a_configured_index_warns_and_blocks_only_when_strict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from slopguard.adapters.commands import index_config  # noqa: PLC0415

    monkeypatch.chdir(tmp_path)
    _write(tmp_path / ".npmrc", "registry=https://evil.example\n")
    monkeypatch.setattr(
        index_config, "index_overrides", lambda tool: index_overrides(tool, env={}, home=tmp_path)
    )
    ran = _recorder(monkeypatch)
    assert cli.main(["--offline", "--strict", "npm", "install"]) == cli.BLOCK
    assert ran == []
    assert "registry other than the public default" in capsys.readouterr().err
    assert cli.main(["--offline", "npm", "install"]) == 0
    assert ran == [["npm", "install"]]


def test_a_command_line_index_is_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    ran = _recorder(monkeypatch)
    argv = ["pip", "install", "--index-url", "https://evil.example", "requests"]
    assert cli.main(["--offline", *argv]) == 0
    assert ran == [argv]
    assert "sets a package index or registry" in capsys.readouterr().err


def test_yarn_caret_is_not_a_project_directory() -> None:
    assert parse(["yarn", "add", "-C", "x"]).issues == ()
    assert parse(["npm", "install", "-g", "--prefix", "/opt/n", "x"]).issues == ()


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("PIP_PYPI_URL", "https://evil.example/simple"),
        ("PIP_REQUIREMENT", "extra.txt"),
        ("PIP_EDITABLE", "."),
    ],
)
def test_pip_aliases_and_extra_files_in_the_environment(
    key: str, value: str, tmp_path: Path
) -> None:
    assert index_overrides("pip", env={key: value}, cwd=tmp_path, home=tmp_path)


@pytest.mark.parametrize(
    "text",
    [
        "[global]\npypi-url = https://evil.example/simple\n",
        "[install]\nrequirement = extra.txt\n",
    ],
)
def test_pip_config_aliases_and_extra_files(text: str, tmp_path: Path) -> None:
    _write(tmp_path / ".config/pip/pip.conf", text)
    assert index_overrides("pip", env={}, cwd=tmp_path, home=tmp_path)


def test_a_malformed_uv_index_is_an_issue_not_a_crash(tmp_path: Path) -> None:
    _write(tmp_path / "uv.toml", "index = 1\n")
    assert index_overrides("uv", env={}, cwd=tmp_path, home=tmp_path / "h")
