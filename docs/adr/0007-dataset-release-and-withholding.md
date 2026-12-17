# ADR 0007: Dataset release and withholding policy

- Status: accepted
- Date: 2026-12-17

## Context

The study produces two kinds of data. Aggregates (rates, intervals, test statistics) are what
readers and reviewers need. Name-level data lists the exact package names models invent. The
most valuable part for an attacker is the names that are hallucinated again and again and are
still unregistered: registering one of those is a slopsquat waiting for its first victim.
Section 2 rule 9 says to publish aggregates only and to keep that list out of the repository.

## Decision

1. **Public artifacts are aggregate-only:** `results/<campaign>/metrics.json` (schema in
   `slopbench/ports/report.py`), `report.md`, `labelled-summary.json`, `paper/generated/`, and the
   release bundle made by `slopbench dataset-export` (those files plus `DATASET.md` and a SHA-256
   `MANIFEST.json`).
2. **Name-level files live only under `withheld/`,** which is git-ignored except for its README:
   - the labelled set;
   - `persistent-unregistered.jsonl` (names hallucinated in every rerun and still `not-found`);
   - synthetic disclosure dry runs.
   The writers refuse any other path (`write_withheld_rows`, `write_draft`).
3. **Export is checked, not trusted.** `dataset-export` scans every public file for any name with
   a withheld verdict (`not-found`, `registered-after-model-release`, `invalid-name`,
   `known-malicious`) as a whole token, and refuses if it finds one. A test runs the fake
   pipeline and asserts that no published artifact contains a fake-world package name.
4. **Dataset download** (`slopbench dataset-fetch`) fetches only the fixed public file names,
   over HTTPS with the shared fetcher (TLS verification, size caps), and accepts a file only if
   its size and SHA-256 match the release pinned in `config/dataset-pins.json`. Redirects follow
   a per-source exact host allow-list (a GitHub release may redirect to
   `release-assets.githubusercontent.com` only). It never downloads or unpacks archives.
   *Amended by [ADR 0011](0011-dataset-download-pins-and-redirects.md); the bundle's own
   `MANIFEST.json` is no longer the trust anchor.*
5. **Access for defenders.** Registry security teams and researchers doing defensive work may
   receive name-level data privately, after the coordinated-disclosure steps
   (disclosures/README.md). Names of packages reported as malicious become public through the
   registries' own advisories, not through this project.
6. **Licences.** Aggregate data is CC BY 4.0; code is Apache-2.0.

## Consequences

- Reproducing per-name results needs the withheld files or a new campaign. The method, tasks,
  prompts (versioned and hashed) and model digests are public, so a campaign can be repeated.
- A future edit that adds a name-level table to the report fails the export check and the
  pipeline test, not a code review alone.
