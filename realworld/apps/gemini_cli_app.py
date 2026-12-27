import json
import subprocess
from pathlib import Path

from common import GEMINI
from project import TASKS, make

make()
settings = Path.home() / ".gemini"
settings.mkdir(exist_ok=True)
chosen = {"security": {"auth": {"selectedType": "gemini-api-key"}}}
(settings / "settings.json").write_text(json.dumps(chosen))
for index, task in enumerate(TASKS):
    again = ["--resume", "latest"] if index else []
    subprocess.run(["gemini", "-m", GEMINI, "-y", "--skip-trust", *again, "-p", task], check=True,
                   stdin=subprocess.DEVNULL)  # fmt: skip
