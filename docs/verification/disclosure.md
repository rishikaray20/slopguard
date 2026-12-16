# Verification: disclosure channels and the OSV report format

Fetched 2026-12-17. Fixtures: `fixtures/disclosure/`.

| # | Fact | Source | Fixture | Status |
|---|---|---|---|---|
| X1 | Malware in a PyPI project is reported while logged in: on the project's page, Security tab, "Report project as malware". The form asks for the project URL, an explanation, and a link to the problematic lines via inspector.pypi.io. Valid reports include "typo-squatting, dependency confusion, data exfiltration, obfuscation, command/control". | https://pypi.org/security/ | `pypi-security-page.txt` | VERIFIED |
| X2 | `security@pypi.org` is for security issues with PyPI *itself*, not for projects hosted on PyPI. Acknowledgement within 48 hours. | https://pypi.org/security/ | `pypi-security-page.txt` | VERIFIED |
| X3 | npm malware: on the package page, click "Report malware". The form asks for name, email, package name, package version(s) and a description with references. npm Security then removes the package, publishes a security placeholder and an advisory. | https://docs.npmjs.com/reporting-malware-in-an-npm-package | `npm-reporting-malware.txt` | VERIFIED |
| X4 | OpenSSF malicious-packages accepts OSV reports by pull request as `osv/malicious/<ecosystem>/<package>/MAL-0000-<name>.json`. `id` and `summary` must not be set. `affected` has exactly one entry with `package.ecosystem` and `package.name`, plus `ranges` or `versions`. `details` explains why it is malicious, what it does and how it triggers. `credits` or `references` says where the report came from. IoCs go in `database_specific.iocs`. | https://github.com/ossf/malicious-packages/blob/main/CONTRIBUTING.md | `malicious-packages-CONTRIBUTING.md` | VERIFIED |
| X5 | Real MAL records use OSV `schema_version` 1.7.3 to 1.9.0 and `affected[0].package.purl` (`pkg:pypi/<name>`, `pkg:npm/<name>`). | osv.md section 2 | `osv/vuln_*_mal.json` | VERIFIED |

Consequences for the generator (`slopbench disclose`):

- **Registry report:** a filled Markdown text that a human pastes into the PyPI or npm web form. Nothing is emailed or posted.
- **OSV draft:** no `id` and no `summary`; one `affected` entry. The draft states plainly that the package code was **not** inspected, because this project never downloads package code (section 2 rule 2). A suspected slopsquat therefore needs human analysis before it can be submitted as malicious.
