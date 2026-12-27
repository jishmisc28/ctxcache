import asyncio

from autogen_agentchat.agents import AssistantAgent
from autogen_ext.models.openai import OpenAIChatCompletionClient
from common import GPT, INSTRUCTIONS, QUESTIONS, TOOLS

client = OpenAIChatCompletionClient(model=GPT, model_info={
    "vision": False, "function_calling": True, "json_output": False, "family": "unknown",
    "structured_output": False, "multiple_system_messages": False})  # fmt: skip
agent = AssistantAgent("support", client, tools=TOOLS, system_message=INSTRUCTIONS,
                       max_tool_iterations=5)  # fmt: skip


async def main() -> None:
    for question in QUESTIONS:
        print((await agent.run(task=question)).messages[-1].to_text())


asyncio.run(main())
