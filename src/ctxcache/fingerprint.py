"""Deterministic per-message fingerprints and rolling segment hashes."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any


class _DecimalEncoder(json.JSONEncoder):
    def default(self, o: Any) -> Any:
        if isinstance(o, Decimal):
            return str(o)
        if isinstance(o, (bytes, bytearray)):
            return hashlib.sha256(o).hexdigest()
        # SDK objects (pydantic models) may appear in a request.
        dump = getattr(o, "model_dump", None)
        if callable(dump):
            return dump()
        return super().default(o)


def canonical_serialize(obj: Any) -> str:
    """Serialize object to JSON deterministically in application key order without float round-tripping."""
    # separators=(',', ':') removes whitespace
    # ensure_ascii=False ensures exact UTF-8 byte representation
    return json.dumps(obj, cls=_DecimalEncoder, separators=(",", ":"), ensure_ascii=False)


def fingerprint_message(msg: Any) -> str:
    """SHA-256 of the whole message, system block, or tool.

    The full content is always hashed. An earlier version looked the digest up by
    role, length, and the first and last 64 bytes, so two messages that differed
    only in the middle shared one fingerprint and the rewrite went unreported.
    """
    if type(msg) is dict and len(msg) == 2 and "role" in msg:
        content = msg.get("content")
        if type(content) is str:  # The common shape. Skips a JSON round trip.
            digest = hashlib.sha256(f"{msg['role']}\0".encode("utf-8", errors="surrogatepass"))
            digest.update(content.encode("utf-8", errors="surrogatepass"))
            return digest.hexdigest()
    return hashlib.sha256(
        canonical_serialize(msg).encode("utf-8", errors="surrogatepass")
    ).hexdigest()


_MARKERS = ("cache_control", "prompt_cache_breakpoint")


def _plain_result(block: dict[str, Any]) -> dict[str, Any]:
    """A tool result as text, when it was sent as a one-item list holding that text."""
    inner = block.get("content")
    if block.get("type") == "tool_result" and isinstance(inner, list) and len(inner) == 1:
        only = inner[0]
        if isinstance(only, dict) and only.get("type") == "text":
            if set(only) <= {"type", "text", *_MARKERS}:
                return {**block, "content": only.get("text")}
    return block


def fingerprint_content(msg: Any) -> str:
    """Fingerprint of what the model reads, ignoring cache markers.

    Applications that mark their newest message move the marker every turn, and
    often switch that message between a string and a one-block list to do it. The
    message is still the same one.
    """
    if isinstance(msg, dict) and any(k in msg for k in _MARKERS):  # a marked tool
        msg = {k: v for k, v in msg.items() if k not in _MARKERS}
    if isinstance(msg, dict) and isinstance(msg.get("content"), list):
        blocks = [
            _plain_result({k: v for k, v in block.items() if k not in _MARKERS})
            if isinstance(block, dict)
            else block
            for block in msg["content"]
            if not (isinstance(block, dict) and set(block) == {"cachePoint"})
        ]
        content: Any = blocks
        if len(blocks) == 1 and isinstance(blocks[0], dict):
            only = blocks[0]
            if set(only) <= {"type", "text"} and isinstance(only.get("text"), str):
                content = only["text"]
        msg = {**msg, "content": content}
    return fingerprint_message(msg)


def rolling_segment_hash(fingerprints: list[str]) -> str:
    """Compute rolling SHA-256 over fingerprints in order so divergence is O(number of messages)."""
    h = hashlib.sha256()
    for fp in fingerprints:
        h.update(fp.encode("utf-8"))
    return h.hexdigest()
