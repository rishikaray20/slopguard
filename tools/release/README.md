# Release inputs

`build-constraints.txt` pins the build backend (`uv_build`) with hashes, so
`uv build --build-constraints tools/release/build-constraints.txt --require-hashes` in
`.github/workflows/release.yml` never resolves an unpinned backend from PyPI.

Regenerate it when `[build-system] requires` changes in a package's pyproject.toml:

```sh
echo 'uv_build>=0.9,<0.14' | uv pip compile - --generate-hashes --python-version 3.12 --no-header -o tools/release/build-constraints.txt
```
