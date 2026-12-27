from aider.coders import Coder
from aider.io import InputOutput
from aider.models import Model
from common import CACHE, CLAUDE
from project import TASKS, make

make()
coder = Coder.create(main_model=Model(f"anthropic/{CLAUDE}"), 
                     fnames=["cart.py", "test_cart.py", "catalog.py"],
                     io=InputOutput(yes=True), cache_prompts=CACHE)  # fmt: skip
for task in TASKS:
    coder.run(task)
