from common import CLAUDE, INSTRUCTIONS, QUESTIONS, TOOLS
from deepagents import create_deep_agent
from langgraph.checkpoint.memory import InMemorySaver

agent = create_deep_agent(model=f"anthropic:{CLAUDE}", tools=TOOLS, system_prompt=INSTRUCTIONS,
                          checkpointer=InMemorySaver())  # fmt: skip
for question in QUESTIONS:
    out = agent.invoke({"messages": [{"role": "user", "content": question}]},
                       {"configurable": {"thread_id": "1"}})  # fmt: skip
    print(out["messages"][-1].content)
