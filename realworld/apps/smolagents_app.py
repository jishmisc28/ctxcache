from common import GPT, INSTRUCTIONS, QUESTIONS, TOOLS
from smolagents import OpenAIModel, ToolCallingAgent, tool

agent = ToolCallingAgent(tools=[tool(t) for t in TOOLS], instructions=INSTRUCTIONS,
                         model=OpenAIModel(model_id=GPT), max_steps=6)  # fmt: skip
for index, question in enumerate(QUESTIONS):
    print(agent.run(question, reset=index == 0))
