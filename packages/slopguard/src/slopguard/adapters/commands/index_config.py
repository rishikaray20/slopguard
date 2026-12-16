"""Find index or registry overrides that come from the environment or config files.

``pip install x`` with ``PIP_INDEX_URL`` set, or ``npm install x`` under an ``.npmrc`` that
names another registry, fetches names from a server slopguard never asked. The verdicts it
gives are about PyPI and npmjs.org, so such an install cannot be checked: the wrapper refuses.

Only the presence of a setting is detected, by its key; a value equal to the public default
is allowed. Files are read with a size cap and never followed beyond what is listed here.
"""

import configparser
import os
import re
import tomllib
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path

from slopguard.ports.parsing import ParseIssue

_CAP = 256 * 1024
_DEFAULTS = frozenset(
    {
        "https://pypi.org/simple",
        "https://pypi.python.org/simple",
        "https://registry.npmjs.org",
        "https://registry.yarnpkg.com",
    }
)
# pip applies every config/env key as the long option of that name, so the hidden alias
# --pypi-url and the options that make ``pip install x`` read more files count as well.
_PIP_ENV = (
    "pip_index_url", "pip_extra_index_url", "pip_find_links", "pip_config_file", "pip_pypi_url",
    "pip_requirement", "pip_editable", "pip_constraint", "pip_group",
)  # fmt: skip
_UV_ENV = (
    "uv_index_url", "uv_extra_index_url", "uv_default_index", "uv_index", "uv_find_links",
    "uv_config_file",
)  # fmt: skip
_NPM_ENV = ("yarn_registry", "yarn_npm_registry_server", "npm_config_userconfig")
_PIP_KEYS = frozenset({"index-url", "extra-index-url", "find-links", "pypi-url"})
_PIP_EXTRA_FILES = frozenset({"requirement", "editable", "constraint", "group"})
_UV_KEYS = ("index-url", "extra-index-url", "find-links", "default-index")
# npm's ini parser unquotes keys, and yarn v1 writes scoped registries quoted.
_NPMRC_KEY = re.compile(
    r"""^\s*["']?(?:@[^:\s"']+:)?registry["']?\s*=\s*(.*)$""", re.MULTILINE | re.IGNORECASE
)
_YARNRC_KEY = re.compile(
    r"""^\s*(?:["']?(?:@[^:\s"']+:)?registry["']?\s+(.*)"""
    r"""|["']?npmRegistryServer["']?\s*:\s*(.*)|["']?npmScopes["']?\s*:)""",
    re.MULTILINE,
)
_TOOL_KIND = {"pip": "pip", "uv": "uv"}


def _is_default(value: str) -> bool:
    return value.strip().strip("\"'").rstrip("/") in _DEFAULTS


def _env_issues(env: Mapping[str, str], names: Sequence[str]) -> Iterator[ParseIssue]:
    lowered = {key.lower(): value for key, value in env.items()}
    for name in names:
        value = lowered.get(name)
        if value and not _is_default(value):
            yield ParseIssue(f"environment {name.upper()}", "custom index or config set")


def _npm_env_issues(env: Mapping[str, str]) -> Iterator[ParseIssue]:
    yield from _env_issues(env, _NPM_ENV)
    for key, value in env.items():
        lowered = key.lower()
        is_registry = lowered.startswith("npm_config_") and lowered.endswith("registry")
        if is_registry and not _is_default(value):
            yield ParseIssue(f"environment {key}", "custom registry set")


def _read_capped(path: Path) -> str | None:
    try:
        with path.open("rb") as handle:
            return handle.read(_CAP).decode("utf-8", errors="replace")
    except OSError:
        return None


type _Redirects = Callable[[Path, str], bool]


def _pattern(pattern: re.Pattern[str]) -> _Redirects:
    """Build a predicate telling whether a matching setting names a non-default server."""

    def redirects(_: Path, text: str) -> bool:
        for match in pattern.finditer(text):
            values = [g for g in match.groups() if g is not None]
            if not values or not all(_is_default(v) for v in values):
                return True
        return False

    return redirects


def _pip_redirects(_: Path, text: str) -> bool:
    """Read pip.conf/pip.ini as pip does: keys lower-cased, ``_`` -> ``-``, ``--`` dropped."""
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    try:
        parser.read_string(text)
    except configparser.Error:
        return True  # pip itself would not run with it; nothing can be said about its index
    for section in parser.sections():
        for key, value in parser.items(section):
            name = key.lower().removeprefix("--").replace("_", "-")
            if name in _PIP_EXTRA_FILES:
                return True
            if name in _PIP_KEYS and not all(_is_default(v) for v in value.split()):
                return True
    return False


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _urls(table: object) -> Iterator[str]:
    """Every index or find-links URL a uv settings table names (strings, lists, index tables)."""
    if not isinstance(table, dict):
        return
    for key in _UV_KEYS:
        yield from _strings(table.get(key))
    entries = table.get("index") or []
    if not isinstance(entries, list):
        yield ""  # not a list of index tables: unreadable, so not the default
        return
    for entry in entries:
        yield str(entry.get("url", "")) if isinstance(entry, dict) else str(entry)
    yield from _urls(table.get("pip"))


def _uv_redirects(path: Path, text: str) -> bool:
    """uv.toml settings are top level; pyproject.toml ones live under ``[tool.uv]``."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return True
    tool = data.get("tool")
    table = data if path.name == "uv.toml" else tool.get("uv") if isinstance(tool, dict) else None
    return not all(_is_default(url) for url in _urls(table))


def _file_issues(paths: Sequence[Path], redirects: _Redirects) -> Iterator[ParseIssue]:
    for path in paths:
        text = _read_capped(path) if path.is_file() else None
        if text is not None and redirects(path, text):
            yield ParseIssue(str(path), "custom index or registry configured")


def _ancestors(cwd: Path, names: Sequence[str]) -> list[Path]:
    return [directory / name for directory in (cwd, *cwd.parents) for name in names]


def _user_files(home: Path, env: Mapping[str, str], relative: Sequence[str]) -> list[Path]:
    roots = [home, home / ".config"]
    roots += [Path(env[k]) for k in ("APPDATA", "XDG_CONFIG_HOME", "VIRTUAL_ENV") if env.get(k)]
    return [root / rel for root in roots for rel in relative]


def _pip_files(cwd: Path, home: Path, env: Mapping[str, str]) -> list[Path]:
    del cwd  # pip reads no project-level config
    system = [Path("/etc/pip.conf"), Path("/etc/xdg/pip/pip.conf")]
    if program_data := env.get("PROGRAMDATA"):
        system.append(Path(program_data) / "pip" / "pip.ini")
    rel = ("pip/pip.conf", "pip/pip.ini", ".pip/pip.conf", "pip.conf", "pip.ini")
    return [*_user_files(home, env, rel), *system]


def _uv_files(cwd: Path, home: Path, env: Mapping[str, str]) -> list[Path]:
    project = _ancestors(cwd, ("uv.toml", "pyproject.toml"))
    return [*project, *_user_files(home, env, ("uv/uv.toml",)), Path("/etc/uv/uv.toml")]


def _npm_files(cwd: Path, home: Path) -> tuple[list[Path], list[Path]]:
    npmrc = [*_ancestors(cwd, (".npmrc",)), home / ".npmrc"]
    yarnrc = [*_ancestors(cwd, (".yarnrc", ".yarnrc.yml")), home / ".yarnrc", home / ".yarnrc.yml"]
    return npmrc, yarnrc


def index_overrides(
    tool: str,
    env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
    home: Path | None = None,
) -> tuple[ParseIssue, ...]:
    """Return one issue per environment variable or config file that redirects ``tool``."""
    env = dict(os.environ) if env is None else env
    cwd = Path.cwd() if cwd is None else cwd
    home = Path.home() if home is None else home
    kind = _TOOL_KIND.get(tool, "npm")
    if kind == "pip":
        found = [
            *_env_issues(env, _PIP_ENV),
            *_file_issues(_pip_files(cwd, home, env), _pip_redirects),
        ]
    elif kind == "uv":
        found = [
            *_env_issues(env, _UV_ENV),
            *_file_issues(_uv_files(cwd, home, env), _uv_redirects),
        ]
    else:
        npmrc, yarnrc = _npm_files(cwd, home)
        found = [
            *_npm_env_issues(env),
            *_file_issues(npmrc, _pattern(_NPMRC_KEY)),
            *_file_issues(yarnrc, _pattern(_YARNRC_KEY)),
        ]
    return tuple(found)
