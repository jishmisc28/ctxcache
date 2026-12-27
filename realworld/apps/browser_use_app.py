import os

from browser_use import Agent, Browser
from common import CLAUDE

PAGE = "data:text/html,<title>Alder</title><h1>Alder Outfitters</h1><p id=price>Tent: 189 euros</p>"
options = {"executable_path": os.environ["CHROMIUM"]} if os.environ.get("CHROMIUM") else {}
agent = Agent(f"Open {PAGE} and tell me the price of the tent.", llm=f"anthropic:{CLAUDE}",
              browser=Browser("chromium", **options))  # fmt: skip
print(agent.run_sync().final_result())
