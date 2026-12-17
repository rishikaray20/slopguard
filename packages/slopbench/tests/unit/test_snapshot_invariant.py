"""ADR 0004 invariant for the harness oracle: snapshot name files confirm, never deny.

``FileOracle`` reads the partial name snapshot mounted into the sandbox. Only an explicit
host-resolved answer may say NOT_FOUND; a name missing from the snapshot is UNKNOWN.
"""

import tempfile
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st
from sb_support import JS, PY

from slopbench.adapters.sandbox.shim_io import FileOracle
from slopguard.domain.names import PackageName
from slopguard.domain.registry import Existence

npm_names = st.from_regex(r"\A[a-z0-9-][a-z0-9._-]{0,16}\Z").filter(JS.is_valid).map(JS.name)
pypi_names = st.from_regex(r"\A[a-z0-9][a-z0-9-]{0,16}\Z").filter(PY.is_valid).map(PY.name)
any_names = st.one_of(npm_names, pypi_names)


@settings(max_examples=60, deadline=None)
@given(listed=st.frozensets(any_names, max_size=12), queries=st.lists(any_names, max_size=12))
def test_snapshot_files_confirm_but_never_deny(
    listed: frozenset[PackageName], queries: list[PackageName]
) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for ecosystem in {PY.id, JS.id}:
            names = sorted(n.value for n in listed if n.ecosystem == ecosystem)
            (root / f"{ecosystem}.txt").write_text("\n".join(names) + "\n", encoding="utf-8")
        oracle = FileOracle(root / "no-answers.jsonl", root)
        for name in [*queries, *listed]:
            answer = oracle.existence(name)
            assert answer is not Existence.NOT_FOUND
            assert (answer is Existence.EXISTS) == (name in listed)
