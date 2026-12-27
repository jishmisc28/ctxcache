from common import CLAUDE
from interpreter import interpreter
from project import TASKS, make

make()
interpreter.llm.model = f"anthropic/{CLAUDE}"
interpreter.llm.context_window, interpreter.llm.max_tokens = 200_000, 4_000
interpreter.auto_run = True
for task in TASKS:
    interpreter.chat(task, display=False)
