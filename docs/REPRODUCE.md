# Reproduce

## Simulator report, no API key

This command does not call a provider. It rewrites `docs/REPORT.md` from the offline simulator. The table in that file is SIM.

```bash
python -m ctxcache.bench.runner --m4 --verify
```

Run it from the repository root with `src` on the path, or with the project virtualenv:

```bash
.venv/bin/python -m ctxcache.bench.runner --m4 --verify
```

Output path: `docs/REPORT.md`.

The process exits 0 when the M4 gate passes. It does not read `bench/live/`.
