"""Two identical calls. No clock, no tool shuffle, no rewritten history."""

import ctxcache
from ctxcache.testing import FakeProvider

STABLE = "Follow the repository rules. " * 800
TOOLS = [
    {"name": "read_file", "description": "Read a file"},
    {"name": "grep_search", "description": "Search the repo"},
]


def main() -> None:
    client = ctxcache.wrap(FakeProvider(provider="gemini", model="gemini-2.5-flash"), mode="safe")
    messages = [{"role": "user", "content": "Find the bug."}]
    for _ in range(2):
        client.models.generate_content(
            model="gemini-2.5-flash",
            system=STABLE,
            messages=messages,
            tools=list(TOOLS),
        )


if __name__ == "__main__":
    main()
