import asyncio

from common import CLAUDE, INSTRUCTIONS, QUESTIONS, TOOLS
from llama_index.core.agent.workflow import FunctionAgent
from llama_index.core.workflow import Context
from llama_index.llms.anthropic import Anthropic

agent = FunctionAgent(tools=TOOLS, llm=Anthropic(model=CLAUDE), system_prompt=INSTRUCTIONS)


async def main() -> None:
    context = Context(agent)
    for question in QUESTIONS:
        print(await agent.run(question, ctx=context))


asyncio.run(main())
