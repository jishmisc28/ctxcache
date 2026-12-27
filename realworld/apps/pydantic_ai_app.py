from common import CACHE, CLAUDE, INSTRUCTIONS, QUESTIONS, TOOLS
from pydantic_ai import Agent

settings = None
if CACHE:
    from pydantic_ai.models.anthropic import AnthropicModelSettings

    settings = AnthropicModelSettings(anthropic_cache_instructions=True,
                                      anthropic_cache_tool_definitions=True,
                                      anthropic_cache_messages=True)  # fmt: skip
agent = Agent(f"anthropic:{CLAUDE}", instructions=INSTRUCTIONS, tools=TOOLS,
              model_settings=settings)  # fmt: skip
history = None
for question in QUESTIONS:
    result = agent.run_sync(question, message_history=history)
    history = result.all_messages()
    print(result.output)
