# Security policy

## Reporting a problem

Please report vulnerabilities **privately**, not in a public issue:

1. Open the repository's **Security** tab on GitHub.
2. Choose **Report a vulnerability** and describe what you found, how to reproduce it, and what it affects.

If that button is not available, open an issue that only asks for a private contact, without details.

Never include real API keys. If one of your keys may have been exposed, revoke it at the provider first.

## Supported versions

MAYA is alpha software. Only the latest version on `main` receives fixes.

## What to expect from the design

- **Public mode** (`MAYA_MEMORY_ENABLED=0`) is meant for untrusted visitors who share one access code. Reports about one visitor reaching another's keys, runs or files, or making the server reach internal addresses or read local files, are especially welcome.
- **Local mode** is for one person on their own computer. Anyone who can log in to a local instance can use its saved keys. With `MAYA_PAPERS_USE_PROXY=1`, the proxy decides where paper requests finally connect, so the protection against internal addresses is weaker.
- The person running a server can see what passes through it, including visitors' keys while a run is in progress. Only enter keys on servers you trust, and set a spending limit at your provider.
