# Source: GET https://docs.github.com/api/article/body?pathname=/en/rest/releases/assets (HTTP 200, 2026-12-17). Excerpt: lines 1-45 of 10,331 bytes.

# REST API endpoints for release assets

Use the REST API to manage release assets.

> [!NOTE]
> Most endpoints use `Authorization: Bearer <YOUR-TOKEN>` and `Accept: application/vnd.github+json` headers, plus `X-GitHub-Api-Version: 2026-03-10`. Curl examples below omit these standard headers for brevity.

## Get a release asset

```
GET /repos/{owner}/{repo}/releases/assets/{asset_id}
```

To download the asset's binary content:

If within a browser, fetch the location specified in the browser_download_url key provided in the response.
Alternatively, set the Accept header of the request to
application/octet-stream.
The API will either redirect the client to the location, or stream it directly if possible.
API clients should handle both a 200 or 302 response.

### Parameters

#### Headers

- **`accept`** (string)
  Setting to `application/vnd.github+json` is recommended.

#### Path and query parameters

- **`owner`** (string) (required)
  The account owner of the repository. The name is not case sensitive.

- **`repo`** (string) (required)
  The name of the repository without the `.git` extension. The name is not case sensitive.

- **`asset_id`** (integer) (required)
  The unique identifier of the asset.

### HTTP response status codes

- **200** - OK

- **302** - Found

