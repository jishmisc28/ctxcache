import subprocess
import sys
from pathlib import Path

from common import CLAUDE
from project import TASKS, make

make()
mini = str(Path(sys.executable).with_name("mini"))
subprocess.run([mini, "-m", f"anthropic/{CLAUDE}", "-t", " Then: ".join(TASKS), "-y", "-l", "0",
                "--exit-immediately"], check=True)  # fmt: skip
