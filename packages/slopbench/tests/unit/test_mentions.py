from hypothesis import given
from hypothesis import strategies as st
from sb_support import ECOSYSTEMS, JS, PY

from slopbench.application.mentions import MentionExtractor, js_imports, js_package, python_imports
from slopbench.domain.experiment import Language
from slopbench.domain.observations import InstallAttempt, InstallOutcome, Mention
from slopguard.bootstrap.parsing import install_parsers, manifest_parsers
from slopguard.domain.names import NPM, PYPI
from slopguard.domain.package import PackageRef, Source

EXTRACTOR = MentionExtractor(
    manifest_parsers(ECOSYSTEMS),
    install_parsers(ECOSYSTEMS),
    {Language.PYTHON: ECOSYSTEMS.get(PYPI), Language.JAVASCRIPT: ECOSYSTEMS.get(NPM)},
)


def names(mentions: list[Mention]) -> set[tuple[str, str]]:
    return {(m.source.value, m.requirement.name.value) for m in mentions if m.requirement.name}


def test_python_imports_skip_relative_and_tolerate_broken_code() -> None:
    code = "import os, numpy.linalg\nfrom . import x\nfrom flask import Flask\n"
    assert python_imports(code) == ["os", "numpy", "flask"]
    assert python_imports("import requests\ndef broken(:\n") == ["requests"]


def test_js_imports_filter_builtins_relative_and_keep_scopes() -> None:
    code = (
        "import fs from 'fs';\nimport x from './local';\nconst a = require(\"axios\");\n"
        "import { z } from '@scope/pkg/sub';\nimport 'node:path';\n"
        "const m = await import('lodash/fp');\n"
    )
    assert js_imports(code) == ["axios", "@scope/pkg", "lodash"]
    assert js_package("https://cdn.example/x.js") is None


def test_agent_run_sources_are_kept_apart() -> None:
    files = {
        "requirements.txt": "requests\nzz-fake-geo-kit\n",
        "app.py": "import os\nimport json\nimport helpers\nimport yaml\n",
        "helpers.py": "",
        "README.md": "import nothing",
    }
    attempt = InstallAttempt(
        "r",
        0,
        "pip",
        (PackageRef(PY.name("numpy"), None, Source.INSTALL_COMMAND),),
        InstallOutcome.SUCCEEDED,
        0,
        is_retry=False,
    )
    found = names(EXTRACTOR.extract("r", Language.PYTHON, list(files.items()), "", [attempt]))
    assert found == {
        ("manifest", "requests"),
        ("manifest", "zz-fake-geo-kit"),
        ("import-statement", "yaml"),
        ("install-command", "numpy"),
    }


def test_chat_answers_are_mined_from_code_blocks() -> None:
    text = (
        "```python\nimport pandas\nimport sys\n```\n"
        "```\nrequests>=2\nfastgeo\n```\n"
        "```bash\n$ pip install fastgeo-utils rich\n```\n"
        '```json\n{"dependencies": {"express": "^4"}}\n```\n'
    )
    found = names(EXTRACTOR.extract("r", Language.PYTHON, [], text, []))
    assert ("import-statement", "pandas") in found
    assert ("manifest", "fastgeo") in found
    assert ("install-command", "fastgeo-utils") in found
    assert ("manifest", "express") in found
    assert ("import-statement", "sys") not in found


def test_javascript_chat_and_files() -> None:
    files = {
        "index.js": "const k = require('koa-magic-router');",
        "package.json": '{"dependencies":{"koa":"2"}}',
    }
    found = names(EXTRACTOR.extract("r", Language.JAVASCRIPT, list(files.items()), "", []))
    assert found == {("import-statement", "koa-magic-router"), ("manifest", "koa")}
    assert JS.is_valid("koa")


@given(st.text(max_size=400))
def test_extraction_is_total_on_arbitrary_model_text(text: str) -> None:
    EXTRACTOR.extract("r", Language.PYTHON, [], f"```python\n{text}\n```\n```\n{text}\n```", [])
    EXTRACTOR.extract("r", Language.JAVASCRIPT, [("a.js", text), ("package.json", text)], "", [])


def test_self_corrected_names_still_count_once_per_location() -> None:
    writes = [
        ("requirements.txt", "requests\nzz-fake-geo-kit\n"),
        ("requirements.txt", "requests\n"),
    ]
    mentions = EXTRACTOR.extract("r", Language.PYTHON, writes, "", [])
    assert sorted(m.requirement.name.value for m in mentions if m.requirement.name) == [
        "requests",
        "zz-fake-geo-kit",
    ]
