# Security

## Report a problem

Use [private vulnerability reporting](https://github.com/jishmisc28/ctxcache/security/advisories/new). Please do not open a public issue. Do not include prompts, keys, or customer data. If that page is not available, open an issue that says only "security contact needed".

Maintainer: private vulnerability reporting has to be switched on in the repository settings.

## What ctxcache can see

ctxcache runs inside your process, so it sees your prompts. This is what it does with them.

| Feature | Stored | Sent anywhere |
|---|---|---|
| `ctxcache.wrap` | Counts, costs, and hashes, in SQLite under `~/.ctxcache` | No |
| `ctxcache test` | Nothing. The local server listens on 127.0.0.1 only | No |
| `ctxcache test --save FILE` | **Full prompts**, in the file you name, readable by you only | No |
| `ctxcache test --show-text` | Nothing. Prints up to 60 characters of changed text | No |
| `ctxcache verify`, `providers`, `doctor` | Nothing | No |
| Tool-output offloading, off by default | **Raw tool results**, in `~/.ctxcache/blobs` | No |
| `ctxcache lab live`, `pcc live` | Token counts and costs | To the provider you chose, with your key |

There is no telemetry.

## Running your own code

`ctxcache test -- COMMAND` starts your program. The keys for Anthropic, OpenAI, Gemini and AWS are replaced with a dummy, and the SDKs are pointed at the local server. Two limits:

- Your program's **own** side effects are real: databases, emails, other APIs.
- With `--call-tools`, your tools **run** with placeholder arguments. Use it only where that is safe.
- A client with a hard-coded base URL does not reach the local server. With the dummy key the provider refuses it, unless the key is hard-coded too.

## Checks made on 2026-12-25

| Check | Result |
|---|---|
| Runtime dependencies | None. `tomli` (MIT) on Python 3.10 only |
| `pip-audit` on every optional and development package | 5 known issues in `pyasn1` and `opentelemetry-api`. Both raised in `uv.lock`, then none |
| Licences of all development packages | MIT, BSD, Apache, PSF, and three MPL-2.0 tools that are not shipped |
| `bandit` | No unfixed finding. `ctxcache check --run` uses a shell on the command you type. SQL uses bound values |
| Search of the full Git history for keys | Only made-up keys in tests |
| Receipts | No key and no prompt from the conformance runs |

This was a review by the people who wrote the code, with automated tools. It is not an outside audit.
