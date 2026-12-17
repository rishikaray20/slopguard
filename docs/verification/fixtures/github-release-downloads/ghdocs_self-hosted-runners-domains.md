# Source: GET https://docs.github.com/api/article/body?pathname=/en/actions/reference/runners/self-hosted-runners (HTTP 200, 2026-12-17). Excerpt: section 'Requirements for communication with GitHub' / 'Accessible domains by function' (lines 156-232).

### Requirements for communication with GitHub

* The self-hosted runner application must be running on the host machine to accept and run GitHub Actions jobs.
* The host machine must have appropriate network access with at least 70 kilobits per second upload and download speed.
* The host machine must be able to make outbound HTTPS connections over port 443.
* Depending on the function of the workflows assigned to your self-hosted runner, the host machine must be able to communicate with the GitHub domains listed below.

### Accessible domains by function

> [!NOTE]
> Some of the domains listed are configured using `CNAME` records. Some firewalls might require you to add rules recursively for all `CNAME` records. Note that the `CNAME` records might change in the future, and that only the domains listed will remain constant.

**Needed for essential operations:**

```shell copy
github.com
api.github.com
*.actions.githubusercontent.com
```

**Needed for downloading actions:**

```shell copy
codeload.github.com
```

**Needed for uploading/downloading job summaries, logs, workflow artifacts, and caches:**

```shell copy
results-receiver.actions.githubusercontent.com
*.blob.core.windows.net
```

**Needed for runner version updates:**

```shell copy
objects.githubusercontent.com
objects-origin.githubusercontent.com
github-releases.githubusercontent.com
github-registry-files.githubusercontent.com
```

**Needed for retrieving OIDC tokens:**

```shell copy
*.actions.githubusercontent.com
```

**Needed for downloading or publishing packages or containers to GitHub Packages:**

```shell copy
*.pkg.github.com
pkg-containers.githubusercontent.com
ghcr.io
```

**Needed for Git Large File Storage**

```shell copy
github-cloud.githubusercontent.com
github-cloud.s3.amazonaws.com
```

**Needed for jobs for Dependabot updates**

```shell copy
dependabot-actions.githubapp.com
```

**Needed for downloading release assets:**

```shell copy
release-assets.githubusercontent.com
```

**Needed for VNet:**

