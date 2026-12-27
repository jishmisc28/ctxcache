from common import CLAUDE, INSTRUCTIONS, QUESTIONS, TOOLS
from crewai import LLM, Agent, Crew, Task
from crewai.tools import tool

agent = Agent(role="Support assistant", goal="Solve the customer's problem", backstory=INSTRUCTIONS,
              tools=[tool(t.__name__)(t) for t in TOOLS], llm=LLM(model=f"anthropic/{CLAUDE}"))  # fmt: skip
tasks = [Task(description=q, expected_output="A short answer", agent=agent) for q in QUESTIONS]
print(Crew(agents=[agent], tasks=tasks).kickoff())
