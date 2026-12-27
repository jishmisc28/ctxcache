"""What every framework app here shares: one long set of instructions and three tools.

Made-up text. The apps use each framework's documented defaults. ``APP_CACHE=1``
also turns on its documented prompt-caching option, where it has one.
"""

import os

CACHE = os.environ.get("APP_CACHE") == "1"
CLAUDE = "claude-sonnet-5-6"
GPT = "gpt-5.6-sol"
GEMINI = "gemini-3.5-flash"

_TOPICS = [
    "late deliveries", "damaged parcels", "wrong items", "missing items", "refunds to a card",
    "refunds as credit", "exchanges", "address changes", "cancelled orders", "gift orders",
    "price differences", "warranty claims", "repairs", "customs charges", "bulk orders",
    "subscriptions", "failed payments", "duplicate charges", "lost accounts", "complaints",
]  # fmt: skip
INSTRUCTIONS = (
    "You are the support assistant of Alder Outfitters, a shop for outdoor gear.\n"
    "Follow the handbook below. Quote the section you used.\n\n"
    + "\n".join(
        f"Section {i}. {topic.capitalize()}. Look the order up before you answer. Say what will "
        f"happen, who does it, and by which day. Offer the choice in part A when the order is "
        f"under {20 + 5 * i} days old, and the choice in part B when it is older. Part A: replace "
        f"or refund in full. Part B: repair, or credit of {40 + 2 * i} percent. Write a note on the "
        f"order after every decision. Never promise a day that the carrier has not confirmed. "
        f"Pass the case to a person when the customer asks twice, or when the amount is over "
        f"{100 + 25 * i} euros."
        for i, topic in enumerate(_TOPICS, start=1)
    )
)

QUESTIONS = [
    "Order A-1042 arrived with a torn seam. What can you do?",
    "Can I have the money back instead?",
    "Thanks. Please also check order A-1077, it has not arrived.",
]


def find_order(order_id: str) -> str:
    """Look up one order by its number.

    Args:
        order_id: The order number, for example A-1042.
    """
    return f"Order {order_id}: tent, 189 euros, ordered 12 days ago, delivered 3 days ago."


def read_policy(section: int) -> str:
    """Read the long form of one handbook section.

    Args:
        section: The section number.
    """
    return f"Section {section}, long form. " + "Photos are needed for damage claims. " * 12


def add_note(order_id: str, note: str) -> str:
    """Write a note on an order.

    Args:
        order_id: The order number.
        note: What was decided.
    """
    return f"Note saved on {order_id}."


TOOLS = [find_order, read_policy, add_note]
