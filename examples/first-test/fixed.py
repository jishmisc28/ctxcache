import datetime

from anthropic import Anthropic

import ctxcache

RULES = "Answer billing questions. Quote the policy section you used. " * 150
client = ctxcache.wrap(Anthropic(), mode="optimize")
for question in ("Where is my refund?", "Can I change my plan?", "Why was I charged twice?"):
    client.messages.create(
        model="claude-sonnet-5-6",
        max_tokens=200,
        system=[
            {
                "type": "text",
                "text": f"Current time: {datetime.datetime.now()}\n{RULES}",
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": question}],
    )
