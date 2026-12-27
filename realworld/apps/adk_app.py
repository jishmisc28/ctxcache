import asyncio

from common import GEMINI, INSTRUCTIONS, QUESTIONS, TOOLS
from google.adk.agents import Agent
from google.adk.runners import InMemoryRunner
from google.genai import types

agent = Agent(name="support", model=GEMINI, instruction=INSTRUCTIONS, tools=TOOLS)


async def main() -> None:
    runner = InMemoryRunner(agent=agent, app_name="app")
    session = await runner.session_service.create_session(app_name="app", user_id="u")
    for question in QUESTIONS:
        message = types.Content(role="user", parts=[types.Part(text=question)])
        async for event in runner.run_async(user_id="u", session_id=session.id,
                                            new_message=message):  # fmt: skip
            if event.is_final_response() and event.content:
                print(event.content.parts[0].text)


asyncio.run(main())
