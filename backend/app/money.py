"""Money, in Indian rupees: one place for the currency, its formatting, and how the planner's weights
were carried over.

Prices, labour rates and freight are set in rupees directly (see `app/data/catalog.py`,
`app/domain/models.py`, `app/engine/logistics.py`). The planner's trade-off weights (a minute late,
a missed promise, moving a job) were first tuned in dollars; they're carried over at the ratio of
labour gross profit per hour, ₹720 (₹1,200 × 60%) to $127.40 ($182 × 70%), so the planner makes the
same choices it was tuned for, in rupees.
"""

from __future__ import annotations

SYMBOL = "₹"
WEIGHT = 720.0 / 127.4  # rupees per dollar-tuned weight unit (labour profit per hour, India : US)


def _group(whole: int) -> str:
    """Indian digit grouping: 1,23,45,678."""
    s = str(whole)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts: list[str] = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


def rupees(value: float, paise: bool = False) -> str:
    """₹1,23,456 (or ₹1,234.50 with paise)."""
    sign = "-" if value < 0 else ""
    value = abs(value)
    if paise:
        whole, frac = divmod(round(value * 100), 100)
        return f"{sign}{SYMBOL}{_group(int(whole))}.{int(frac):02d}"
    return f"{sign}{SYMBOL}{_group(round(value))}"


def lakh(value: float) -> str:
    """A yearly figure the Indian way: ₹38.2 lakh (or ₹1.2 crore)."""
    if abs(value) >= 1e7:
        return f"{SYMBOL}{value / 1e7:.1f} crore"
    return f"{SYMBOL}{value / 1e5:.1f} lakh"
