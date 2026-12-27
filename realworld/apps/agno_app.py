from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.anthropic import Claude
from common import CACHE, CLAUDE, INSTRUCTIONS, QUESTIONS, TOOLS

model = Claude(id=CLAUDE, cache_system_prompt=CACHE, cache_tools=CACHE)
agent = Agent(model=model, instructions=INSTRUCTIONS, tools=TOOLS, db=InMemoryDb(),
              add_history_to_context=True)  # fmt: skip
for question in QUESTIONS:
    print(agent.run(question, session_id="s1").content)
