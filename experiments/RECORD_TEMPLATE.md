# Experiment record

One run lives in `experiments/<date>-<name>/`.

- `RECORD.md` is this template, filled in.
- Raw output sits next to it (stdout, JSON, or the report file the command wrote).

Do not put API keys, request bodies, or prompt text in the record.

## RECORD.md

```markdown
# <date> <name>

- Command:
- Commit:
- Provider: simulator
- Tag: SIM
- Result:
- What was not measured:
```

`Provider` is a provider name or the word `simulator`. `Tag` is `LIVE` or `SIM`. A LIVE record points at a file under `bench/live/`. A SIM record does not quote a LIVE receipt in the result line.
