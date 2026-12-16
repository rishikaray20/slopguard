# ADR 0009: Policy weights, thresholds and how they are fitted

- Status: accepted
- Date: 2026-12-17

## Context

The guard combines six soft signals into a score in [0, 1] and maps it to allow, warn or block with
two thresholds. Weights and thresholds must be fitted on data the reported results do not use, and
must stay explainable.

## Decision

1. **Signal shapes are fixed priors** (`slopguard.domain.scoring`):
   - age: <7 d → 1.0, <30 d → 0.7, <90 d → 0.4, <1 y → 0.15, else 0;
   - downloads: 1 − log10(weekly+1)/log10(100 001);
   - release history: one release +0.6 (two releases +0.3), one maintainer +0.3;
   - typosquat: from 0.6 at similarity 0.85 up to 0.8, +0.2 for edit distance ≤ 1;
   - cross-ecosystem: 0.8 when the name is popular in another ecosystem but not in its own;
   - lockfile history: 1.0 when the name is new to the project.
2. **Weights are non-negative** and normalised to sum to 1. Fitting uses L2-regularised logistic
   regression with projected gradient descent (pure Python, deterministic), **on the DEV split only**.
   Names already decided by a hard fact are left out of fitting.
3. **Thresholds** are chosen on dev benign names: block at the lowest score that blocks at most 1%
   of benign names, warn at the lowest score that flags at most 5% (warn ≤ block).
4. **The labelled set is split by task** (ADR 0005 / M8): a task's names never appear in both
   splits. The test split is touched once, for reported numbers.
5. **Shipped default = documented priors.** When this was built only the fake world existed, and
   fitting on it would be meaningless. The shipped `default_policy.yaml` therefore uses priors:
   typosquat 0.25, downloads 0.25, age 0.20, release history 0.15, cross-ecosystem 0.10, lockfile 0.05;
   warn at 0.35, block at 0.60. `slopbench fit-policy` writes a candidate `fitted-policy.yaml` for
   review. Replacing the default with fitted values is a deliberate, reviewed change (DEFERRED D10).

## Consequences

- With the priors, a brand-new, single-release, almost-undownloaded package blocks, while an
  obscure but established package (years old, several releases, hundreds of weekly downloads) is
  allowed. The fake-world tests cover both.
- Limitation: PyPI download counts are available only for packages on the top-packages list (no
  verified bulk PyPI download API). Other PyPI names get `downloads: unavailable`, which adds no
  score.
