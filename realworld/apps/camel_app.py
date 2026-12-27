from camel.agents import ChatAgent
from camel.models import ModelFactory
from camel.types import ModelPlatformType
from common import CACHE, CLAUDE, INSTRUCTIONS, QUESTIONS, TOOLS

model = ModelFactory.create(ModelPlatformType.ANTHROPIC, CLAUDE,
                            model_config_dict={"cache_control": "5m"} if CACHE else {})  # fmt: skip
agent = ChatAgent(INSTRUCTIONS, model=model, tools=TOOLS)
for question in QUESTIONS:
    print(agent.step(question).msgs[0].content)
