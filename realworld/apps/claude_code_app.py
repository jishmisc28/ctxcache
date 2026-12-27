import subprocess

from common import CLAUDE
from project import TASKS, make

make()
for index, task in enumerate(TASKS):
    again = ["--continue"] if index else []
    subprocess.run(["claude", "-p", "--model", CLAUDE, "--allowedTools", "Bash,Read,Edit", *again,
                    "--", task], check=True, stdin=subprocess.DEVNULL)  # fmt: skip
