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

Re-run on 2026-11-30, commit `3824a3f`, tag SIM. Exit 0. `docs/REPORT.md` did not change. The stdout is `experiments/2026-11-30-m4-sim/stdout.txt`. The record is `experiments/2026-11-30-m4-sim/RECORD.md`.

The process exits 0 when the M4 gate passes. It does not read `bench/live/`.
