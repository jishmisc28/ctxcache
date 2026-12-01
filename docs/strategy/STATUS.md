# Status

Current milestone: M0. M1 has not started.

Plan for this block:

- Set `__version__` to the same value as `pyproject.toml`.
- Move unwrapped measurements and the 42% figure out of the top of the README.
- Document the clone test command as `pip install -e ".[dev]"` then `pytest -q -m "not contract"`.
- Keep a provider response when usage accounting raises.
- Send `prompt_cache_key` only when the caller passes `session_id`.

Blocker: PyPI upload needs a token this machine does not have. The tag can be cut. `pip install ctxcache==0.4.3` stays unmet until that upload.
