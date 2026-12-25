"""Model prices: input_cost and output_cost in USD per 1 million tokens (None = unknown).

cheapest_first mirrors frontend/src/pricing.ts so the gateway and the admin screens agree on "cheapest".
parse_costs reads the free-text `costs` that older versions stored, for the one-time migration.
"""
import re

Costs = tuple[float | None, float | None]  # (input_cost, output_cost)

_NONZERO_PRICE = re.compile(r"\$\s*0*[1-9]|\$\s*0*\.0*[1-9]")
# "$2.50 per 1M input tokens", "$0.02 per 1,000 tokens", "$5.00 per 1M tokens"
_TOKEN_PRICE = re.compile(
    r"\$\s*(\d[\d,]*(?:\.\d+)?)\s*per\s+(?:(\d[\d,]*(?:\.\d+)?)\s*([km]|million|thousand)?\s+)?"
    r"(input|output)?\s*tokens?\b",
    re.IGNORECASE,
)
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6}


def parse_costs(costs: str) -> Costs:
    """Prices per 1M input and output tokens from text like '$0.15 per 1M input tokens, $0.60 per 1M
    output tokens'. A price that doesn't say input or output counts for both; 'Free' is 0 and 0.
    Prices per image, minute, character, credit etc. can't be expressed per token, so they give None."""
    input_cost: float | None = None
    output_cost: float | None = None
    for match in _TOKEN_PRICE.finditer(costs):
        amount_text, quantity_text, scale, kind = match.groups()
        try:
            amount = float(amount_text.replace(",", ""))
            quantity = float(quantity_text.replace(",", "")) if quantity_text else 1.0
        except ValueError:
            continue
        quantity *= _SCALE.get((scale or "").lower(), 1.0)
        per_million = round(amount * 1e6 / quantity, 6)
        kind = (kind or "").lower()
        if kind in ("input", "") and input_cost is None:
            input_cost = per_million
        if kind in ("output", "") and output_cost is None:
            output_cost = per_million
    if input_cost is None and output_cost is None and re.search(r"\bfree\b", costs, re.IGNORECASE):
        if not _NONZERO_PRICE.search(costs):
            return 0.0, 0.0
    return input_cost, output_cost


def cheapest_first(items: list, costs_of) -> list:
    """Sort `items` (all of one model type) cheapest first, like the admin screen's dropdown:
    by input cost, then output cost; unknown costs come last."""

    def key(item):
        input_cost, output_cost = costs_of(item)
        return (input_cost is None, input_cost or 0.0, output_cost is None, output_cost or 0.0)

    return sorted(items, key=key)  # stable: callers pass items sorted by name for ties
