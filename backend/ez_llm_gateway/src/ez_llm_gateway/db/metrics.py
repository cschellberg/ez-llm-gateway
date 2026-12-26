"""Database access for gateway_model_metrics, gateway_errors and gateway_token_consumption."""
import re
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ez_llm_gateway.db.models import GatewayError, GatewayModelMetrics, GatewayTokenConsumption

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


def _metrics_for(session: Session, gateway_model_id: int) -> GatewayModelMetrics:
    metrics = session.scalar(
        select(GatewayModelMetrics).where(GatewayModelMetrics.gateway_model_id == gateway_model_id)
    )
    if metrics is None:
        metrics = GatewayModelMetrics(
            gateway_model_id=gateway_model_id, successful_invocations=0, failed_invocations=0
        )
        session.add(metrics)
    return metrics


def record_success(
    session: Session,
    gateway_model_id: int,
    llm_model_id: int,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    text_reasoning_output_tokens: int | None = None,
) -> None:
    """Count a successful invocation and add its gateway_token_consumption row."""
    metrics = _metrics_for(session, gateway_model_id)
    metrics.successful_invocations += 1
    # Added by id, not through LLMModel.token_consumption, so the llm_models row isn't marked
    # changed (that would clear the gateway list cache on every answer).
    session.add(
        GatewayTokenConsumption(
            llm_model_id=llm_model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            text_reasoning_output_tokens=text_reasoning_output_tokens,
        )
    )
    session.commit()


def record_failure(session: Session, gateway_model_id: int, error_message: str | None = None) -> None:
    """Count a failed invocation. A gateway_errors row is added only if there is an error message
    (not None, empty or whitespace-only)."""
    metrics = _metrics_for(session, gateway_model_id)
    metrics.failed_invocations += 1
    if error_message and error_message.strip():
        metrics.errors.append(GatewayError(error_message=error_message))
    session.commit()


def _daily_cost(*usage: tuple[int | None, float | None]) -> float | None:
    """The sum over (tokens, price per 1M tokens) pairs; None if tokens were used at a price that isn't known."""
    total = 0.0
    for tokens, cost in usage:
        if tokens:
            if cost is None:
                return None
            total += tokens * cost / 1_000_000
    return total


def list_gateway_metrics(session: Session, since: datetime) -> list[dict]:
    """One entry per gateway model (zeros if it has never been called), sorted by model name.

    daily_cost is the cost of the tokens recorded in gateway_token_consumption from `since` on.
    """
    from ez_llm_gateway.db.models import GatewayModel, LLMModel

    since = since.astimezone(timezone.utc) if since.tzinfo else since.replace(tzinfo=timezone.utc)
    if session.get_bind().dialect.name == "sqlite":
        since = since.replace(tzinfo=None)  # SQLite stores CURRENT_TIMESTAMP as naive UTC text
    tokens = (
        select(
            GatewayTokenConsumption.llm_model_id,
            func.coalesce(func.sum(GatewayTokenConsumption.input_tokens), 0).label("input_tokens"),
            func.coalesce(func.sum(GatewayTokenConsumption.output_tokens), 0).label("output_tokens"),
            func.coalesce(func.sum(GatewayTokenConsumption.text_reasoning_output_tokens), 0).label(
                "text_reasoning_output_tokens"
            ),
        )
        .where(GatewayTokenConsumption.created_at >= since)
        .group_by(GatewayTokenConsumption.llm_model_id)
        .subquery()
    )

    error_count = (
        select(func.count(GatewayError.id))
        .where(GatewayError.gateway_model_metrics_id == GatewayModelMetrics.id)
        .correlate(GatewayModelMetrics)
        .scalar_subquery()
    )
    rows = session.execute(
        select(
            GatewayModelMetrics,
            error_count,
            LLMModel,
            tokens.c.input_tokens,
            tokens.c.output_tokens,
            tokens.c.text_reasoning_output_tokens,
        )
        .select_from(GatewayModel)
        .join(GatewayModel.llm_model)
        .outerjoin(GatewayModelMetrics, GatewayModelMetrics.gateway_model_id == GatewayModel.id)
        .outerjoin(tokens, tokens.c.llm_model_id == LLMModel.id)
        .order_by(LLMModel.model_name)
    ).all()
    return [
        {
            "model_name": llm.model_name,
            "successful_invocations": metrics.successful_invocations if metrics else 0,
            "failed_invocations": metrics.failed_invocations if metrics else 0,
            "error_count": errors or 0,
            "daily_cost": _daily_cost(
                (input_tokens, llm.input_cost),
                (output_tokens, llm.output_cost),
                (reasoning_tokens, llm.text_reason_output_cost),
            ),
        }
        for metrics, errors, llm, input_tokens, output_tokens, reasoning_tokens in rows
    ]


def list_gateway_errors(session: Session, gateway_model_id: int) -> list[dict]:
    """All recorded errors of one gateway model, newest first."""
    errors = session.scalars(
        select(GatewayError)
        .join(GatewayModelMetrics)
        .where(GatewayModelMetrics.gateway_model_id == gateway_model_id)
        .order_by(GatewayError.id.desc())
    ).all()
    return [
        {
            "id": error.id,
            "error_message": error.error_message,
            # SQLite returns CURRENT_TIMESTAMP (UTC) without a time zone.
            "created_at": error.created_at
            if error.created_at.tzinfo
            else error.created_at.replace(tzinfo=timezone.utc),
        }
        for error in errors
    ]
