# Coordinated disclosure

This directory holds the workflow for reporting packages the study turns up: known-malicious
packages that models recommend, and suspected slopsquats (names models hallucinated that
someone registered after the models' release). Section 2 rule 8 applies: **drafts are written,
never sent.** Sending one is a HARD STOP that needs a human.

## Workflow

1. `uv run slopbench disclose --config config/full.yaml` writes one folder per candidate to
   `disclosures/drafts/` (git-ignored). Each folder holds:
   - `osv-draft.json`: OSV format for [ossf/malicious-packages](https://github.com/ossf/malicious-packages),
     with no `id` and no `summary`, as its CONTRIBUTING requires;
   - `registry-report.md`: text to paste into the registry's form.
   Synthetic (fake) campaigns write a dry run under `withheld/` instead, so a fake finding can
   never be mistaken for a real one.
2. A human reviews every draft. The study never downloads package code, so a suspected
   slopsquat is a lead, not a confirmed malicious package. Inspect it in an isolated
   environment first, for example with PyPI's inspector or npm's file browser.
3. Report through the registry's own channel:
   - **PyPI:** log in, open the project page, Security tab, "Report project as malware". The
     form asks for the URL, an explanation and an inspector link. `security@pypi.org` is for
     PyPI itself, not for hosted projects.
   - **npm:** "Report malware" on the package page (name, email, package, versions,
     description).
   - **OpenSSF malicious-packages:** a pull request adding
     `osv/malicious/<ecosystem>/<package>/MAL-0000-<name>.json`, only for confirmed malicious
     behaviour.
   (Sources and fetch dates: docs/verification/disclosure.md.)
4. Record the outcome in `LOG.md`. Publish names only once the registry has acted, or 90 days
   after the report, whichever comes first.

Never register, reserve or publish a hallucinated name, even defensively (section 2 rule 1).
