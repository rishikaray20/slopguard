# Paper

`main.tex` (acmart, `sigconf,review,anonymous`) reads every result through `\sgval{key}` from
`generated/macros.tex`. It also inputs the generated tables (`table-*.tex`) and pgfplots
figures (`fig-*.tex`). `generated/` is git-ignored and is rebuilt from raw results:

```sh
make report CONFIG=config/full.yaml   # results/full/metrics.json -> paper/generated/
make paper                            # report, then latexmk -pdf main.tex
```

- Without `generated/`, the paper still compiles and shows `[missing: key]` placeholders. With
  synthetic (fake) data, the abstract's data note says SYNTHETIC.
- A unit test (`test_every_value_the_paper_reads_is_generated`) checks that every `\sgval` key
  used here is produced by the renderer.
- `references.bib`: entries whose details could not be fully verified carry a `VERIFY` note
  (see `docs/verification/prior-work.md`).
- Building needs a TeX distribution with acmart and pgfplots, which the build host did not
  have (DEFERRED.md D17).
