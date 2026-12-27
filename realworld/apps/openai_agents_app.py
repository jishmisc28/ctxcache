import asyncio

from agents import Agent, Runner, SQLiteSession, function_tool
from common import GPT, INSTRUCTIONS, QUESTIONS, TOOLS

agent = Agent(name="Support", instructions=INSTRUCTIONS, model=GPT,
              tools=[function_tool(t) for t in TOOLS])  # fmt: skip


async def main() -> None:
    session = SQLiteSession("s1")
    for question in QUESTIONS:
        print((await Runner.run(agent, question, session=session)).final_output)


asyncio.run(main())
