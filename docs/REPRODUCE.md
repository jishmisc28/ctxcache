# Reproduce

## Set up

```bash
./scripts/setup.sh        # virtual environment, SDKs, tests, quick benchmark
```

## Simulated benchmark, no key

```bash
ctxcache lab run --receipts bench/receipts --out ctxcache-lab
```

About a minute and a half on four cores. The simulated rows are the same on every run. The overhead timings are not, because they depend on your machine. To open the result, use `ctxcache-lab/dashboard.html`. The published copy is in `bench/results/2026-12-24/`.

## Live calls, costs money

```bash
ctxcache lab live --transport claude-cli --model claude-haiku-5-5 --limit-usd 0.40
ctxcache lab live --transport anthropic --model claude-haiku-5-5 --limit-usd 0.40   # ANTHROPIC_API_KEY
ctxcache lab live --transport openai --model gpt-5.6-luna --limit-usd 1             # OPENAI_API_KEY
python bench/lab/validate_model.py bench/receipts/live/*.jsonl
```

The `anthropic` run is the most useful one still missing: it would test ctxcache's own markers.

## Waiting time on a local model

```bash
pip install llama-cpp-python
python bench/lab/local_engine.py --gguf qwen2.5-0.5b-instruct-q4_k_m.gguf --out receipts.jsonl
```

The model file is not in the repository. Its SHA-256 is in every receipt row.

## Older simulator report

```bash
python bench/m4/freeze_report.py     # rewrites docs/REPORT.md
```

That simulator gives Anthropic cache hits even when no marker was sent, so prefer `ctxcache lab run`.
