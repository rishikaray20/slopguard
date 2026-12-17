"""Find index or registry overrides that come from the environment or config files.

``pip install x`` with ``PIP_INDEX_URL`` set, or ``npm install x`` under an ``.npmrc`` that
names another registry, fetches names from a server slopguard never asked. The verdicts it
gives are about PyPI and npmjs.org, so such a setting is a ``SOURCE`` finding (a warning, or a
block with ``--strict``). Settings that make the install read more requirements than the
command shows (``PIP_REQUIREMENT``, ``editable`` in pip.conf) and config files that cannot be
read as the tool would read them are ``UNCHECKED``: the fast parse cannot vouch for them.

Only the presence of a setting is detected, by its key; a value equal to the public default
is allowed. Files are read with a size cap and never followed beyond what is listed here; a
file longer than the cap is UNCHECKED, since the tool reads all of it.
"""

import configparser
import os
import re
import tomllib
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path

from slopguard.adapters.commands.uv_settings import uv_settings_kind
from slopguard.adapters.parsing.npm_config import (
    default_paths,
    env_settings,
    is_source_setting,
    npmrc_settings,
)
from slopguard.ports.parsing import IssueKind, ParseIssue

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
# A proxy or CA bundle lets a third party serve any package (bypass review R1-r1-5).
_PIP_ENV = (
    "pip_index_url", "pip_extra_index_url", "pip_find_links", "pip_config_file", "pip_pypi_url",
    "pip_trusted_host", "pip_proxy", "pip_cert", "pip_client_cert",
)  # fmt: skip
_PIP_EXTRA_ENV = ("pip_requirement", "pip_editable", "pip_constraint", "pip_group")
# Build constraints (R1-r1-6), forced source builds (R2-r1-6) and another interpreter, whose
# own site config pip then reads (R1-r1-3): not checked, so the install stops.
_PIP_BUILD_ENV = ("pip_build_constraint", "pip_no_binary", "pip_python")
_UV_ENV = (
    "uv_index_url", "uv_extra_index_url", "uv_default_index", "uv_index", "uv_find_links",
    "uv_override", "uv_torch_backend", "uv_insecure_host",
)  # fmt: skip
# Files the fast check does not read, and forced source builds (uv add --help; re-check item 3).
_UV_EXTRA_ENV = ("uv_constraint", "uv_build_constraint", "uv_no_binary", "uv_no_binary_package")
# Another config file or project than the scan reads, like --config-file and --directory.
_UV_MOVED_ENV = ("uv_config_file", "uv_working_dir", "uv_project")
EXTRA_REQUIREMENTS = "adds requirements the command line does not show"
NOT_FOLLOWED = "makes the tool read, build or run something the fast check does not follow"
UNREADABLE_CONFIG = "config file the tool would read could not be read the same way"
_NPM_ENV = ("yarn_registry", "yarn_npm_registry_server")
_PIP_KEYS = frozenset(
    {
        "index-url", "extra-index-url", "find-links", "pypi-url", "trusted-host", "proxy", "cert",
        "client-cert",
    }
)  # fmt: skip
_PIP_EXTRA_FILES = frozenset(
    {"requirement", "editable", "constraint", "group", "build-constraint", "python"}
)
_UV_KEYS = ("index-url", "extra-index-url", "find-links", "default-index")
# yarn v1 writes scoped registries quoted.
_YARNRC_KEY = re.compile(
    r"""^\s*(?:["']?(?:@[^:\s"']+:)?registry["']?\s+(.*)"""
    r"""|["']?npmRegistryServer["']?\s*:\s*(.*)|["']?npmScopes["']?\s*:)""",
    re.MULTILINE,
)
_TOOL_KIND = {"pip": "pip", "uv": "uv"}


def _is_default(value: str) -> bool:
    return value.strip().strip("\"'").rstrip("/") in _DEFAULTS


def _env_issues(
    env: Mapping[str, str],
    names: Sequence[str],
    kind: IssueKind = IssueKind.SOURCE,
    message: str = "",
) -> Iterator[ParseIssue]:
    lowered = {key.lower(): value for key, value in env.items()}
    default = "custom index or config set" if kind is IssueKind.SOURCE else EXTRA_REQUIREMENTS
    message = message or default
    for name in names:
        value = lowered.get(name)
        if value and not _is_default(value):
            yield ParseIssue(f"environment {name.upper()}", message, kind)


def _npm_env_issues(env: Mapping[str, str], home: Path) -> Iterator[ParseIssue]:
    """``npm_config_*`` variables that set a registry, proxy, TLS trust, cache or config file.

    npm exports its config to the scripts it runs, with the default paths spelled out (cache,
    userconfig, globalconfig); a value equal to npm's default is not a source.
    """
    yield from _env_issues(env, _NPM_ENV)
    settings = list(env_settings(env))
    prefix = next((value for _, key, value in settings if key == "prefix"), None)
    defaults = default_paths({"prefix": prefix}, env, home)
    for variable, key, value in settings:
        if is_source_setting(key, value, defaults):
            yield ParseIssue(f"environment {variable}", "package source set", IssueKind.SOURCE)


class _TooLong:
    """A config file longer than the cap: the tool reads what slopguard would not."""


_TOO_LONG = _TooLong()


def _read_capped(path: Path) -> str | _TooLong | None:
    """Return a config file's text, ``_TOO_LONG`` past the cap, None when it cannot be read."""
    try:
        with path.open("rb") as handle:
            data = handle.read(_CAP + 1)
    except OSError:
        return None
    return _TOO_LONG if len(data) > _CAP else data.decode("utf-8", errors="replace")


# None: the file sets nothing of interest; otherwise the kind of issue it raises.
type _Redirects = Callable[[Path, str], IssueKind | None]


def _pattern(pattern: re.Pattern[str]) -> _Redirects:
    """Build a check telling whether a matching setting names a non-default server."""

    def redirects(_: Path, text: str) -> IssueKind | None:
        for match in pattern.finditer(text):
            values = [g for g in match.groups() if g is not None]
            if not values or not all(_is_default(v) for v in values):
                return IssueKind.SOURCE
        return None

    return redirects


def _npmrc(env: Mapping[str, str], home: Path) -> _Redirects:
    """Read ``.npmrc`` as npm does (adapters.parsing.npm_config).

    ``prefix`` in a project ``.npmrc`` moves the global config file npm then reads
    (``<prefix>/etc/npmrc``), so there it counts as a source; in the user's own file it only
    says where global packages go.
    """
    user = home / ".npmrc"

    def redirects(path: Path, text: str) -> IssueKind | None:
        for key, value in npmrc_settings(text, env):
            project_prefix = path != user and key.lower() == "prefix"
            if project_prefix or is_source_setting(key, value):
                return IssueKind.SOURCE
        return None

    return redirects


def _pip_setting(key: str, value: str) -> IssueKind | None:
    name = key.lower().removeprefix("--").replace("_", "-")
    forces_build = name == "no-binary" and set(value.split(",")) != {":none:"}
    if name in _PIP_EXTRA_FILES or forces_build:
        return IssueKind.UNCHECKED
    if name in _PIP_KEYS and not all(_is_default(v) for v in value.split()):
        return IssueKind.SOURCE
    return None


def _pip_redirects(_: Path, text: str) -> IssueKind | None:
    """Read pip.conf/pip.ini as pip does: keys lower-cased, ``_`` -> ``-``, ``--`` dropped."""
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    try:
        parser.read_string(text)
    except configparser.Error:
        return IssueKind.UNCHECKED  # pip would not run with it; nothing can be said
    kinds = {_pip_setting(k, v) for s in parser.sections() for k, v in parser.items(s)}
    if IssueKind.UNCHECKED in kinds:
        return IssueKind.UNCHECKED
    return IssueKind.SOURCE if IssueKind.SOURCE in kinds else None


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


def _uv_redirects(path: Path, text: str) -> IssueKind | None:
    """uv.toml settings are top level; pyproject.toml ones live under ``[tool.uv]``.

    Settings the resolver does not see (adapters.commands.uv_settings) come first.
    """
    try:
        data = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, RecursionError):
        return IssueKind.UNCHECKED
    tool = data.get("tool")
    table = data if path.name == "uv.toml" else tool.get("uv") if isinstance(tool, dict) else None
    settings = uv_settings_kind(table)
    if settings is IssueKind.UNCHECKED:
        return settings
    return settings if all(_is_default(url) for url in _urls(table)) else IssueKind.SOURCE


_FILE_MESSAGES = {
    IssueKind.SOURCE: "custom index or registry configured",
    IssueKind.UNCHECKED: f"{UNREADABLE_CONFIG}, or it {EXTRA_REQUIREMENTS} or {NOT_FOLLOWED}",
}


def _file_issues(paths: Sequence[Path], redirects: _Redirects) -> Iterator[ParseIssue]:
    for path in paths:
        text = _read_capped(path) if path.is_file() else None
        if isinstance(text, _TooLong):
            yield ParseIssue(str(path), f"{UNREADABLE_CONFIG} (over {_CAP // 1024} KiB)")
            continue
        kind = redirects(path, text) if text is not None else None
        if kind is not None:
            yield ParseIssue(str(path), _FILE_MESSAGES[kind], kind)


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
    xdg = env.get("XDG_CONFIG_DIRS") or "/etc/xdg"
    system = [Path(d) / "uv" / "uv.toml" for d in xdg.split(os.pathsep) if d]
    return [*project, *_user_files(home, env, ("uv/uv.toml",)), *system, Path("/etc/uv/uv.toml")]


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
            *_env_issues(env, _PIP_EXTRA_ENV, IssueKind.UNCHECKED),
            *_env_issues(env, _PIP_BUILD_ENV, IssueKind.UNCHECKED, NOT_FOLLOWED),
            *_file_issues(_pip_files(cwd, home, env), _pip_redirects),
        ]
    elif kind == "uv":
        found = [
            *_env_issues(env, _UV_ENV),
            *_env_issues(env, (*_UV_EXTRA_ENV, *_UV_MOVED_ENV), IssueKind.UNCHECKED, NOT_FOLLOWED),
            *_file_issues(_uv_files(cwd, home, env), _uv_redirects),
        ]
    else:
        npmrc, yarnrc = _npm_files(cwd, home)
        found = [
            *_npm_env_issues(env, home),
            *_file_issues(npmrc, _npmrc(env, home)),
            *_file_issues(yarnrc, _pattern(_YARNRC_KEY)),
        ]
    return tuple(found)
