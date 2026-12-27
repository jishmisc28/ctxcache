from common import CACHE, CLAUDE, INSTRUCTIONS, QUESTIONS, TOOLS
from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver

middleware = []
if CACHE:
    from langchain_anthropic.middleware import AnthropicPromptCachingMiddleware

    middleware = [AnthropicPromptCachingMiddleware()]
agent = create_agent(f"anthropic:{CLAUDE}", tools=TOOLS, system_prompt=INSTRUCTIONS,
                     middleware=middleware, checkpointer=InMemorySaver())  # fmt: skip
for question in QUESTIONS:
    out = agent.invoke({"messages": [{"role": "user", "content": question}]},
                       {"configurable": {"thread_id": "1"}})  # fmt: skip
    print(out["messages"][-1].content)
