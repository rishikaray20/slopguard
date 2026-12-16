# Deferred setup and live runs (for the owner)

Everything here was skipped on purpose during the autonomous build, either because a dependency was absent or because it is a HARD STOP (credentials, publishing, disclosure). Run in this order.

| ID | What | Why deferred | Exact command / action |
|---|---|---|---|
| D1 | Put uv on PATH | Installed at user scope during the build | PowerShell: `$env:PATH = "$env:APPDATA\Python\Python314\Scripts;$env:PATH"` |
