# Verification: prior work (bibliography and headline numbers)

- Verified on: 2026-12-17 (local date; fetched 2026-12-16 ~18:50-19:10 UTC)
- Fixtures: `docs/verification/fixtures/prior-work/` (USENIX landing page HTML, arXiv API XML, GitHub/Zenodo API JSON, artifact README, Crossref query result, `refs.bib`)
- The paper PDF was downloaded to a scratch directory for reading. It is not redistributed in the repo. sha256 of https://www.usenix.org/system/files/usenixsecurity25-spracklen.pdf = `b12c62ed298a1eeb830a66aa5de4f7746da3e90b50c6f2d51bfaaf74d6381934` (760,927 bytes).

## 1. Spracklen et al., USENIX Security 2025

Sources:
- USENIX landing page: https://www.usenix.org/conference/usenixsecurity25/presentation/spracklen (saved `usenix_presentation.html`; it has the official BibTeX)
- Paper PDF: https://www.usenix.org/system/files/usenixsecurity25-spracklen.pdf
- arXiv: https://arxiv.org/abs/2406.10279 (v1 2024-06-12, v3 2025-03-02; comment "To appear in the 2025 USENIX Security Symposium"); saved `arxiv_2406.10279.xml`

### Bibliographic data

| Item | Value | Verdict |
|---|---|---|
| Authors | Joseph Spracklen, Raveen Wijewickrama, A H M Nazmus Sakib (UT San Antonio); Anindya Maiti (U. Oklahoma); Bimal Viswanath (Virginia Tech); Murtuza Jadliwala (UT San Antonio) | VERIFIED (USENIX page, arXiv) |
| Title | "We Have a Package for You! A Comprehensive Analysis of Package Hallucinations by Code Generating LLMs" | VERIFIED |
| Venue | 34th USENIX Security Symposium (USENIX Security 25), Seattle, WA, August 2025; USENIX Association | VERIFIED |
| Pages | 3687-3706 | VERIFIED (USENIX BibTeX; PDF running footers show 3687...) |
| ISBN | 978-1-939133-52-6 | VERIFIED |
| DOI | **USENIX assigns no DOI.** arXiv DOI: `10.48550/arXiv.2406.10279`. Artifact DOI: `10.5281/zenodo.14676377` | VERIFIED |
| Award | "Distinguished Paper Award Winner" (USENIX page) | VERIFIED |

### Headline numbers

PDF page *n* corresponds to proceedings page 3685+*n* (PDF page 1 is a cover sheet).

| Claim | Found? | Where | Exact wording / nuance | Verdict |
|---|---|---|---|---|
| 576,000 code samples | yes | Abstract (p. 3687); Sec. 4 (p. 3692): "19,200 code samples per model (16 Python tests + 14 JavaScript tests * 19,200 = 576,000 total code samples)"; Sec. 5.1 (p. 3693) | "30 tests" = 16 Python + 14 JS model runs | VERIFIED |
| 16 LLMs | yes | Abstract: "Using 16 popular LLMs for code generation and two unique prompt datasets" | 16 models for Python, 14 for JavaScript | VERIFIED |
| 19.7% (440,445 of 2.23M) hallucinated | yes | Sec. 5.1 "Prevalence of Package Hallucinations" (p. 3693): "These 30 tests generated a total of 2.23 million packages ..., of which 440,445 (19.7%) were determined to be hallucinations"; also the Conclusion | The denominator is *packages* (package recommendations), not code samples | VERIFIED |
| 205,474 unique names | yes | Abstract; Sec. 5.1 (p. 3693): "including 205,474 unique non-existent packages" | | VERIFIED |
| 21.7% open-source vs 5.2% commercial | yes | Abstract: "at least 5.2% for commercial models and 21.7% for open-source models"; Sec. 5.1 (p. 3693): "GPT series models were found to be 4 times less likely ... 5.2% compared to 21.7%" | "Commercial" = the GPT-series models tested. These are averages | VERIFIED |
| 43% repeated in all 10 reruns | yes | Sec. 5.3 "Model Behaviors (RQ3)", "Frequency of Repeated Hallucinations" (p. 3695): "We randomly sampled 500 prompts that generated package hallucinations ... repeated those queries 10 times ... 43% of hallucinated packages were repeated in all 10 queries, while 39% did not repeat at all ... 58% of the time, a hallucinated package is repeated more than once in 10 iterations" | This comes from a 500-prompt subsample, not the whole corpus. Say so when citing | VERIFIED |

Other useful numbers from Sec. 5.1: GPT-4 Turbo had the lowest rate (3.59%). DeepSeek 1B was the best open-source model (13.63%). Python averaged 15.8% vs JavaScript 21.3%.

### Dataset / prompt release and licence

- The paper (footnote 1, p. 3688, and "Open Science", p. 3700) says: "All code and datasets can be found at: https://zenodo.org/records/14676377 or https://github.com/Spracks/PackageHallucination". It also says: "we will not release our master list of hallucinated package names or the detailed results of our individual tests to the public ... will be shared responsibly by request to verified researchers." **The prompts are released; the hallucinated-name master list is not public.** VERIFIED.
- **Zenodo record 14676377** (`zenodo_14676377.json`): DOI `10.5281/zenodo.14676377` (concept DOI `10.5281/zenodo.14676376`), published 2025-01-17, access `open`, **licence `cc-by-4.0` (Creative Commons Attribution 4.0 International)**. One file: `Artifacts_Submission.zip`, 9,934,802,766 bytes (~9.9 GB). Only one version exists. VERIFIED.
- **GitHub repo** https://github.com/Spracks/PackageHallucination (HEAD `bd3031cce6a0007997a0604d3ad3365031ed79b2`, created 2025-01-24, last push 2026-08-14). Contains `Data/Python/{LLM_AT.json, LLM_LY.json, SO_AT.json, SO_LY.json, false_positive_packages.csv, pypi_package_names.csv}`, `Data/Javascript/`, and scripts. **Licence: none in the repo.** The GitHub licence API returns 404, and `LICENSE`, `LICENSE.md` and `LICENSE.txt` all return 404 on `main`. The README shows an MIT badge and says "This project is licensed under the [MIT License](LICENSE)", but that link points to a file that does not exist. Verdict: **the GitHub repo has no licence file, so its MIT status is UNVERIFIED** (a README claim only). The Zenodo archive of the same artifacts is clearly CC-BY-4.0. **Recommendation: take the prompt datasets from Zenodo under CC-BY-4.0 with attribution. Do not rely on the README's MIT claim.** Superseded / not used: nothing was taken from the GitHub repo, and the Zenodo copy is the cited source (docs/tasks.md, paper/references.bib).

## 2. 2026 replication at SCORED '26

**Found.** Aleksandr Churilov (Independent Researcher), "The Range Shrinks, the Threat Remains: Re-evaluating LLM Package Hallucinations on the 2026 Frontier-Model Cohort".

| Item | Evidence | Verdict |
|---|---|---|
| Accepted at SCORED '26 | https://scored.dev/accepted_submissions/ lists it first under "Research Papers" | VERIFIED |
| Venue facts | SCORED 2026 = "conference on Software Supply Chain Offensive Research and Ecosystem Defenses", **held 2026-10-06 as part of OpenSSF Community Day Europe** (Linux Foundation event; the program links events.linuxfoundation.org). The site says SCORED is hosted "as part of OpenSSF and in cooperation with ACM" and that it publishes proceedings. Earlier editions (2022-2025) were ACM workshops co-located with CCS | VERIFIED |
| "ACM SCORED 2026" proceedings / DOI | Crossref has SCORED proceedings for 2022-2025 (e.g. 2025: DOI 10.1145/3733827) but **no 2026 volume and no record for this paper** (query saved as `crossref_churilov.json`). The paper also does not appear in the presented program on https://scored.dev/program/ | **UNVERIFIED** (no ACM DOI or page numbers; it may not be in ACM DL yet). Tracked as DEFERRED D17 (`VERIFY` note in paper/references.bib). Re-checked 2026-12-17 (section 4): still no record |
| arXiv | https://arxiv.org/abs/2605.17062: v1 2026-05-16, v2 2026-06-11, v3 2026-08-09, **v4 2026-11-09**. Single author. Saved `arxiv_2605.17062.xml`, `arxiv_2605.17062_abstract_v4.txt` | VERIFIED |
| Five frontier models | v1-v3 abstract: Claude Sonnet 4.6, Claude Haiku 4.5, GPT-5.4-mini, Gemini 2.5 Pro, DeepSeek V3.2; 199,845 prompts (v4: 199,840 generations) | VERIFIED |
| Rates 3.6-5.0% of mentions | **v4 abstract only**: "Hallucination rates are 3.6-5.0% of package mentions (2.2-3.4% of generations)" | VERIFIED for arXiv v4, **not** for the SCORED version (see below) |
| >=23 suggested names previously hosted malware | v4 abstract: "at least 23 package names that the models suggest had previously hosted malware later removed by the registries" | VERIFIED (arXiv v4) |
| One name registered with malware after the runs | v4 abstract: "one hallucinated name was registered with malware after our runs" | VERIFIED (arXiv v4) |

**Important attribution caveat.** The v4 arXiv comment says: "v4: preregistered live revalidation against PyPI and npm; numbers revised (Sec. 7); new analysis of registrations of hallucinated names (Sec. 8). **Supersedes v1-v3 and the SCORED '26 version.**" Versions v1-v3 (May-Aug 2026; v3 is contemporaneous with the SCORED camera-ready deadline) report **4.62% (Claude Haiku 4.5) to 6.10% (GPT-5.4-mini)** and 127 names shared by all five models (53 still registrable after disclosure). They contain neither the 3.6-5.0% figure nor the malware findings. So the numbers you listed come from **arXiv v4 (2026-11-09), not from the SCORED '26 paper**. I did not obtain the SCORED proceedings text itself, so what exactly the SCORED version reports is UNVERIFIED (superseded: no number is taken from the SCORED text; every figure is cited from arXiv v4). Cite as "Churilov, SCORED '26; numbers from arXiv:2605.17062v4".

Other v4 findings: names shared by all five models fell from 127 to 104 (26 of the earlier entries were correct imports whose module name differs from the package name). About 1% of hallucinated names were registered within six months, at the same rate for published and unpublished names. Python exceeds JavaScript for every model.

Artifacts (from the v4 comment): code https://github.com/churik5/slopsquatting-replication-2026 (MIT per the GitHub licence API, HEAD `042358b00172dd9c72286d225b107a4fa19c4a30`) and https://github.com/churik5/slopsquatting-revalidation-2026 (MIT, HEAD `5ce38748c480ebae81a2598fd1d06138a493ae5d`). VERIFIED.

Secondary coverage (not used as evidence for numbers): Socket blog https://socket.dev/blog/slopsquatting-targets-across-frontier-llms; InfoWorld https://www.infoworld.com/article/4200884.

## 3. BibTeX

See `fixtures/prior-work/refs.bib`. Entries: `spracklen2025package` (fully verified), `spracklen2025package_arxiv`, `spracklen2025package_artifact` (Zenodo), `churilov2026range` (SCORED; has a `note = {VERIFY: ...}` field for the missing DOI/pages and the version caveat), `churilov2026range_arxiv` (v4).

## 4. Re-check 2026-12-17: ACM DOI and pages of Churilov, SCORED '26 (DEFERRED D17)

Sources (fetched 2026-12-17, `curl -sS --max-time 20 -A "slopguard-verification/0.1"`):
- Crossref REST API `https://api.crossref.org/works`: five queries (exact title, author + topic, container title "SCORED" since 2026-01-01, title words since 2026-01-01, and SCORED proceedings volumes under prefix 10.1145).
- arXiv API `https://export.arxiv.org/api/query?id_list=2605.17062` (the `journal_ref` and `doi` fields).
- ACM Digital Library search `https://dl.acm.org/action/doSearch?AllField=Churilov+package+hallucinations`.
- https://scored.dev/accepted_submissions/.
- WebSearch for the exact title plus "SCORED 2026 doi 10.1145".

Observations:
- Crossref: neither the title query nor the author query returns the paper. The top hits are unrelated: an ACS supporting-information record, IEEE hallucination papers, and a news item. A `container-title=SCORED` query filtered to 2026 returns `total-results 0`. Crossref has SCORED proceedings volumes only for **2022 (10.1145/3560835), 2023 (10.1145/3605770), 2024 (10.1145/3689944) and 2025 (10.1145/3733827)**. There is no 2026 volume.
- arXiv 2605.17062 has **no `<arxiv:journal_ref>` and no `<arxiv:doi>`** element. The comment still reads "Supersedes v1-v3 and the SCORED '26 version" (v4, updated 2026-11-09T17:07:41Z).
- ACM DL search answered **403** with a Cloudflare "Just a moment..." challenge page, so it cannot be searched from a script.
- scored.dev lists the title but gives no DOI, page numbers or dl.acm.org link.
- WebSearch: no relevant result.

Fixture: `fixtures/prior-work/crossref_churilov_2026-12-17.txt` (query URLs, totals, returned DOIs/titles/pages, arXiv fields, ACM status).

| ID | Claim | Verdict | Notes |
|---|---|---|---|
| PW-S1 | Churilov, SCORED '26 has an ACM DOI and page numbers | **UNVERIFIED** | No Crossref record, no 2026 SCORED volume in Crossref, no arXiv journal-ref/DOI; ACM DL search blocked (403). Keep the `VERIFY` note in `paper/references.bib` and cite arXiv:2605.17062v4 |

Owner action (D17): open `https://dl.acm.org/action/doSearch?AllField=%22The+Range+Shrinks%22` in a browser. Then re-run `curl -sS --max-time 20 -A "slopguard-verification/0.1" "https://api.crossref.org/works?query.bibliographic=The+Range+Shrinks+the+Threat+Remains&filter=prefix:10.1145&rows=5"` until a `10.1145/...` record with a `page` field appears.


Verifier re-check (2026-12-17, independent pass): the owner command above returned 200 with only unrelated 10.1145 records. `query.container-title=SCORED` from 2026-01-01 still returned `total-results` 0. The arXiv API entry for 2605.17062 still has no `journal_ref` or `doi`, and its comment still says "Supersedes v1-v3 and the SCORED '26 version". PW-S1 stays UNVERIFIED.
