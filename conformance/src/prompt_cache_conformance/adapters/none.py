"""Baseline: send the request as it is."""

from _adapter import serve

serve(
    {"name": "none", "version": "-"},
    transform=lambda m: {"requests": [c["request"] for c in m["calls"]]},
)
