import json
import os
import subprocess

from common import CLAUDE
from project import TASKS, make

make()
options = {"baseURL": os.environ["ANTHROPIC_BASE_URL"] + "/v1"}
os.environ["OPENCODE_CONFIG_CONTENT"] = json.dumps({"provider": {"anthropic": {"options": options}}})
# The packaged model list is older than the model. This is the documented way to update it.
subprocess.run(["opencode", "models", "--refresh"], check=True, stdout=subprocess.DEVNULL)
for index, task in enumerate(TASKS):
    again = ["--continue"] if index else []
    subprocess.run(["opencode", "run", "-m", f"anthropic/{CLAUDE}", *again, task], check=True,
                   stdin=subprocess.DEVNULL)  # fmt: skip
