from common import CACHE, CLAUDE, INSTRUCTIONS, QUESTIONS, TOOLS
from strands import Agent, tool
from strands.models.anthropic import AnthropicModel

options = {}
if CACHE:
    from strands.models import CacheConfig

    options["cache_config"] = CacheConfig(strategy="auto")
model = AnthropicModel(model_id=CLAUDE, max_tokens=1024, **options)
agent = Agent(model=model, system_prompt=INSTRUCTIONS, tools=[tool(t) for t in TOOLS])
for question in QUESTIONS:
    agent(question)
