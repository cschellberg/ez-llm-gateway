"""Model prices: input_cost and output_cost in USD per 1 million tokens (None = unknown).

cheapest_first mirrors frontend/src/pricing.ts so the gateway and the admin screens agree on "cheapest".
"""


def cheapest_first(items: list, costs_of) -> list:
    """Sort `items` (all of one model type) cheapest first, like the admin screen's dropdown:
    by input cost, then output cost; unknown costs come last."""

    def key(item):
        input_cost, output_cost = costs_of(item)
        return (input_cost is None, input_cost or 0.0, output_cost is None, output_cost or 0.0)

    return sorted(items, key=key)  # stable: callers pass items sorted by name for ties
