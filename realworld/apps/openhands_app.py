import os

from common import CLAUDE
from openhands.sdk import LLM, Conversation
from openhands.tools.preset.default import get_default_agent
from project import TASKS, make

root = make()
llm = LLM(model=f"anthropic/{CLAUDE}", api_key=os.environ["ANTHROPIC_API_KEY"], usage_id="agent")
conversation = Conversation(agent=get_default_agent(llm=llm, cli_mode=True), workspace=str(root))
for task in TASKS:
    conversation.send_message(task)
    conversation.run()
