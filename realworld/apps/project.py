"""A small Git project for the coding agents, made fresh in the current directory."""

import os
import subprocess
from pathlib import Path

FILES = {
    "cart.py": "def total(prices, discount=0):\n    return sum(prices) - discount\n",
    "test_cart.py": "from cart import total\n\n\ndef test_total():\n"
    "    assert total([10, 5], 20) == 0\n",
    "README.md": "# Cart\n\nAdds up prices. A discount must never make the total negative.\n",
}
FILES["catalog.py"] = "PRICES = {\n" + "".join(
    f'    "{kind}-{size}": {{"cents": {n * 250 + 999}, "weight_grams": {n * 40 + 120}}},\n'
    for n, (kind, size) in enumerate(
        (k, s) for k in ("tent", "stove", "rope", "lamp", "boot", "pack") for s in range(24)
    )
) + "}\n"
TASKS = [
    "Fix the failing test in test_cart.py.",
    "Add a test for an empty cart.",
    "Say in the README that totals stop at zero.",
]


def make() -> Path:
    root = Path("shop").absolute()
    root.mkdir()
    for name, text in FILES.items():
        (root / name).write_text(text)
    git = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com"]
    subprocess.run([*git, "init", "-q"], cwd=root, check=True)
    subprocess.run([*git, "add", "."], cwd=root, check=True)
    subprocess.run([*git, "commit", "-q", "-m", "Start"], cwd=root, check=True)
    os.chdir(root)
    return root
