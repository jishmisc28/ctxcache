"""One long working day of a deepagents assistant: sub-agents, breaks, and a summary.

deepagents starts summarising near the size limit of the model. ``trigger`` lowers that
to 30,000 tokens, with its documented setting, so that it happens in a short test.
"""

from common import CLAUDE, INSTRUCTIONS, TOOLS
from deepagents import create_deep_agent
from deepagents.backends import StateBackend
from deepagents.middleware.summarization import SummarizationMiddleware
from langchain.chat_models import init_chat_model
from langgraph.checkpoint.memory import InMemorySaver


def read_case_file(order_id: str) -> str:
    """Read every message and photo note of one case."""
    line = "The customer wrote on day {n} about order {o}. The photo shows the {n}th seam. "
    return "".join(line.format(n=n, o=order_id) for n in range(120))


model = init_chat_model(f"anthropic:{CLAUDE}")
summary = SummarizationMiddleware(model=model, backend=StateBackend(), trigger=("tokens", 30_000),
                                  keep=("messages", 6))  # fmt: skip
agent = create_deep_agent(model=model, tools=[*TOOLS, read_case_file], middleware=[summary],
                          system_prompt=INSTRUCTIONS, checkpointer=InMemorySaver())  # fmt: skip
for case in range(1, 17):
    out = agent.invoke({"messages": [{"role": "user", "content": f"Next is case A-{1000 + case}."}]},
                       {"configurable": {"thread_id": "1"}})  # fmt: skip
    print(case, out["messages"][-1].content)
