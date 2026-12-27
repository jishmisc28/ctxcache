import os
import subprocess

from common import GPT
from project import TASKS, make

make()
url = os.environ["OPENAI_BASE_URL"]
provider = f'{{name="local",base_url="{url}",env_key="OPENAI_API_KEY",wire_api="responses"}}'
options = ["-m", GPT, "-c", "model_provider=local", "-c", f"model_providers.local={provider}",
           "--dangerously-bypass-approvals-and-sandbox"]  # fmt: skip
for index, task in enumerate(TASKS):
    again = ["resume", "--last"] if index else []
    subprocess.run(["codex", "exec", *again, *options, task], check=True, stdin=subprocess.DEVNULL)
