"""Second call sends the same tools in the reverse order."""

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
    client.models.generate_content(
        model="gemini-2.5-flash",
        system=STABLE,
        messages=messages,
        tools=list(TOOLS),
    )
    client.models.generate_content(
        model="gemini-2.5-flash",
        system=STABLE,
        messages=messages,
        tools=list(reversed(TOOLS)),
    )


if __name__ == "__main__":
    main()
