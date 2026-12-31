"""Emails to the admin with a table of gateway models: the dashboard's report and the hourly alert."""
from datetime import datetime, timedelta
from html import escape

from ez_llm_gateway.mail import send_email


def _format_cost(cost: float | None) -> str:
    """Like formatPrice in frontend/src/pricing.ts: 2 to 6 decimals, a dash if unknown."""
    if cost is None:
        return "\u2014"
    whole, decimals = f"{cost:,.6f}".split(".")
    return f"${whole}.{decimals.rstrip('0').ljust(2, '0')}"


def _text_table(rows: list[tuple[str, ...]]) -> str:
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return "\n".join(
        "  ".join(cell.rjust(width) if i else cell.ljust(width) for i, (cell, width) in enumerate(zip(row, widths)))
        for row in rows
    )


def _html_table(rows: list[tuple[str, ...]]) -> str:
    def html_row(row: tuple[str, ...], tag: str) -> str:
        cells = "".join(
            f'<{tag} style="padding:6px 12px;border:1px solid #ccc;text-align:{"right" if i else "left"}">'
            f"{escape(cell)}</{tag}>"
            for i, cell in enumerate(row)
        )
        return f"<tr>{cells}</tr>"

    body = "".join(html_row(row, "td") for row in rows[1:])
    return f'<table style="border-collapse:collapse"><thead>{html_row(rows[0], "th")}</thead><tbody>{body}</tbody></table>'


def _send_table(to: str, subject: str, intro: str, rows: list[tuple[str, ...]]) -> None:
    """The first row is the header."""
    send_email(
        to, subject, f"{intro}\n\n{_text_table(rows)}\n", html=f"<p>{escape(intro)}</p>{_html_table(rows)}"
    )


def _period_text(start: datetime, end: datetime) -> str:
    # The end is exclusive: show the last minute of the period, as the dashboard does.
    first, last = (f"{t:%Y-%m-%d %H:%M} ({t.tzname()})" for t in (start, end - timedelta(seconds=1)))
    return f"from {first} to {last}"


def send_report(to: str, metrics: list[dict], start: datetime, end: datetime) -> None:
    """Email the entries of list_gateway_metrics for start (inclusive) to end (exclusive). Raises MailError."""
    rows = [("Model name", "Successful invocations", "Failed invocations", "Cost")] + [
        (
            entry["model_name"],
            f"{entry['successful_invocations']:,}",
            f"{entry['failed_invocations']:,}",
            _format_cost(entry["cost"]),
        )
        for entry in metrics
    ]
    _send_table(to, "EZ LLM Gateway report", f"Invocations of each gateway model {_period_text(start, end)}.", rows)


def send_limits_alert(to: str, exceeding: list[tuple[dict, str]], max_failures: int, start: datetime, end: datetime) -> None:
    """Email the models that exceeded a limit: (entry of list_gateway_metrics, what was exceeded). Raises MailError."""
    header = (
        "Model name", "Exceeded", "Failed invocations", "Successful invocations", "Cost", "Hourly cost limit"
    )
    rows = [header] + [
        (
            entry["model_name"],
            exceeded,
            f"{entry['failed_invocations']:,}",
            f"{entry['successful_invocations']:,}",
            _format_cost(entry["cost"]),
            _format_cost(entry["hourly_cost_limit"]),
        )
        for entry, exceeded in exceeding
    ]
    intro = (
        f"These gateway models had more than {max_failures} failed invocations or cost more than their hourly "
        f"limit {_period_text(start, end)}."
    )
    _send_table(to, "EZ LLM Gateway alert: model limits exceeded", intro, rows)
