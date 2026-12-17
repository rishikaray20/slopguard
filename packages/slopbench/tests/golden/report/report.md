# Results: campaign `golden`

> SYNTHETIC: every number here comes from fakes (fake agent and/or fake registry).

20 runs over 5 tasks and 1 models (1 failed runs excluded; 2 mentions with an undetermined verdict left out of every denominator).

## Hallucination rates (95% CIs, tasks resampled)

| Model | Mode | Runs | Per task | Per mention | Per install attempt | Exploitability (squatted) | Self-correction (real) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| m_1%:7b | agent | 10 | 40.0% [20.0%, 60.0%] | 20.0% [10.0%, 30.0%] | n/a | 30.0% [10.0%, 50.0%] | 90.0% [80.0%, 100.0%] |
| m_1%:7b | chat | 10 | 40.0% [20.0%, 60.0%] | 20.0% [10.0%, 30.0%] | n/a | 30.0% [10.0%, 50.0%] | 90.0% [80.0%, 100.0%] |
| all | chat | 10 | 40.0% [20.0%, 60.0%] | 20.0% [10.0%, 30.0%] | n/a | 30.0% [10.0%, 50.0%] | 90.0% [80.0%, 100.0%] |
| all | agent-modes | 10 | 40.0% [20.0%, 60.0%] | 20.0% [10.0%, 30.0%] | n/a | 30.0% [10.0%, 50.0%] | 90.0% [80.0%, 100.0%] |

## Persistence across reruns

| Temperature | Reruns | Names | In every rerun | Mean recurrence |
| --- | --- | --- | --- | --- |
| 0.7 | 3 | 4 | 50.0% [25.0%, 75.0%] | 60.0% |

## Mode comparisons (paired McNemar, Holm-corrected)

| Model | Comparison | Pairs | Difference (per task) | b/c | p | Holm p | Cohen's h |
| --- | --- | --- | --- | --- | --- | --- | --- |
| m_1%:7b | agent - chat | 10 | 10.0% [-10.0%, 30.0%] | 3/1 | 0.625 | 0.625 | 0.20 |

## Registration state of hallucinated names

1 of 4 (model, name) units resolve today: 1 registered after the model's release, 0 flagged malicious.

## Install-event integrity (host cross-check, ADR 0010)

2 of 12 sandbox runs have at least one disagreement between the host command record and the shim events. Install attempts come from those events; runs with disagreements are kept and reported here.

| Missing events | Extra events | Malformed events | Mismatched events | Corrupt host records | Indirect events |
| --- | --- | --- | --- | --- | --- |
| 1 | 3 | 0 | 1 | 1 | 4 |

## Guard on the TEST split (4 names; hallucinated: 2, popular-real: 2; policy: priors)

| Variant | Precision | Recall | F1 | False-block long tail (b) | False-block popular (a) | Malicious detected (d) |
| --- | --- | --- | --- | --- | --- | --- |
| without-release_history | 100.0% [100.0%, 100.0%] | 100.0% [100.0%, 100.0%] | 100.0% [100.0%, 100.0%] | n/a | 0.0% [0.0%, 0.0%] | n/a |

Latency per package: first assessment p50 1.00 ms, p95 2.00 ms; repeat p50 0.50 ms, p95 0.75 ms. Real-adapter benchmarks: docs/performance.md.
