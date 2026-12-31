"""Database access for gateway_response: records each model invocation and sums them up for the dashboard."""
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ez_llm_gateway.db.models import GatewayModel, GatewayResponse, LLMModel

MAX_ERROR_LENGTH = 500
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def shorten_error(message: str, secret: str | None = None) -> str:
    """At most two sentences (and MAX_ERROR_LENGTH characters), with `secret` masked.

    An empty (or whitespace-only) message stays empty.
    """
    text = " ".join(message.split())
    if secret:
        text = text.replace(secret, "***")
    text = " ".join(_SENTENCE_END.split(text)[:2])
    if len(text) > MAX_ERROR_LENGTH:
        text = text[: MAX_ERROR_LENGTH - 1].rstrip() + "…"
    return text


def record_response(
    session: Session,
    llm_model_id: int,
    successful: bool,
    created_at: datetime,
    error: str | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    text_reasoning_output_tokens: int | None = None,
) -> None:
    """Add the gateway_response row of one invocation. Chats use response_writer.push_response instead."""
    # Added by id, not through LLMModel.responses, so the llm_models row isn't marked changed (that
    # would clear the gateway list cache on every answer).
    session.add(
        GatewayResponse(
            llm_model_id=llm_model_id,
            successful=successful,
            created_at=created_at,
            error=error or None,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            text_reasoning_output_tokens=text_reasoning_output_tokens,
        )
    )
    session.commit()


def _cost(*usage: tuple[int | None, float | None]) -> float | None:
    """The sum over (tokens, price per 1M tokens) pairs; None if tokens were used at a price that isn't known."""
    total = 0.0
    for tokens, cost in usage:
        if tokens:
            if cost is None:
                return None
            total += tokens * cost / 1_000_000
    return total


def _in_period(session: Session, start: datetime, end: datetime) -> list:
    """Conditions for the responses from start (inclusive) to end (exclusive)."""
    start, end = (
        t.astimezone(timezone.utc) if t.tzinfo else t.replace(tzinfo=timezone.utc) for t in (start, end)
    )
    if session.get_bind().dialect.name == "sqlite":
        # SQLite stores CURRENT_TIMESTAMP as naive UTC text without fractions, which sorts just before the
        # same time as a parameter ("12:00:00" < "12:00:00.000000"), hence the microsecond.
        start, end = (t.replace(tzinfo=None) - timedelta(microseconds=1) for t in (start, end))
    return [GatewayResponse.created_at >= start, GatewayResponse.created_at < end]


def list_gateway_metrics(session: Session, start: datetime, end: datetime) -> list[dict]:
    """One entry per gateway model for the period (zeros if it wasn't called), sorted by model name."""
    totals = (
        select(
            GatewayResponse.llm_model_id,
            func.sum(case((GatewayResponse.successful, 1), else_=0)).label("successful"),
            func.sum(case((GatewayResponse.successful, 0), else_=1)).label("failed"),
            func.sum(GatewayResponse.input_tokens).label("input_tokens"),
            func.sum(GatewayResponse.output_tokens).label("output_tokens"),
            func.sum(GatewayResponse.text_reasoning_output_tokens).label("reasoning_tokens"),
        )
        .where(*_in_period(session, start, end))
        .group_by(GatewayResponse.llm_model_id)
        .subquery()
    )
    rows = session.execute(
        select(LLMModel, totals)
        .select_from(GatewayModel)
        .join(GatewayModel.llm_model)
        .outerjoin(totals, totals.c.llm_model_id == LLMModel.id)
        .order_by(LLMModel.model_name)
    ).all()
    return [
        {
            "model_name": row.LLMModel.model_name,
            "successful_invocations": row.successful or 0,
            "failed_invocations": row.failed or 0,
            "hourly_cost_limit": row.LLMModel.hourly_cost_limit,
            "cost": _cost(
                (row.input_tokens, row.LLMModel.input_cost),
                (row.output_tokens, row.LLMModel.output_cost),
                (row.reasoning_tokens, row.LLMModel.text_reason_output_cost),
            ),
        }
        for row in rows
    ]


def list_gateway_errors(session: Session, llm_model_id: int, start: datetime, end: datetime) -> list[dict]:
    """The model's errors in the period: each different message once, with how often and when last, newest first."""
    last_at = func.max(GatewayResponse.created_at).label("last_at")
    rows = session.execute(
        select(GatewayResponse.error, func.count().label("count"), last_at)
        .where(
            GatewayResponse.llm_model_id == llm_model_id,
            GatewayResponse.successful.is_(False),
            *_in_period(session, start, end),
        )
        .group_by(GatewayResponse.error)
        .order_by(last_at.desc(), func.max(GatewayResponse.id).desc())
    ).all()
    return [
        {
            "error": row.error,
            "count": row.count,
            # SQLite returns CURRENT_TIMESTAMP (UTC) without a time zone.
            "last_at": row.last_at if row.last_at.tzinfo else row.last_at.replace(tzinfo=timezone.utc),
        }
        for row in rows
    ]
