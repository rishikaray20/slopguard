"""Pure helpers about command lines (no execution)."""

from pathlib import PurePath, PureWindowsPath

_SCRIPT_SUFFIXES = (".exe", ".cmd", ".bat", ".ps1")


def program_name(arg0: str) -> str:
    r"""Return the bare program name: ``C:\x\pip3.exe`` -> ``pip3``, ``npm.cmd`` -> ``npm``."""
    base = PureWindowsPath(arg0).name if "\\" in arg0 else PurePath(arg0).name
    lowered = base.lower()
    for suffix in _SCRIPT_SUFFIXES:
        lowered = lowered.removesuffix(suffix)
    return lowered
