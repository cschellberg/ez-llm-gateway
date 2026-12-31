"""Database access for the gateway_models table, plus the cached model list.

The list returned by list_gateway_models_cached() (gateway_models joined with llm_models) is
kept in memory. It is dropped whenever a session commits a change to a GatewayModel, LLMModel or
LLMProvider row, wherever that change comes from (the API, the initial LLM data fill, ...). The cache is per
process: with several uvicorn workers, each one keeps and clears its own copy.
"""
import threading
from itertools import chain

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from ez_llm_gateway.db.models import GatewayModel, LLMModel, LLMProvider

_CHANGED_FLAG = "gateway_models_list_changed"

_cache_lock = threading.Lock()
_cached_list: list[dict] | None = None
_cache_generation = 0  # bumped on every invalidation, so a load that raced a change isn't kept


def get_llm_model_by_name(session: Session, model_name: str) -> LLMModel | None:
    return session.scalar(select(LLMModel).where(LLMModel.model_name == model_name))


def get_gateway_model_by_name(session: Session, model_name: str) -> GatewayModel | None:
    return session.scalar(
        select(GatewayModel).join(GatewayModel.llm_model).where(LLMModel.model_name == model_name)
    )


def add_gateway_model(session: Session, llm_model: LLMModel) -> GatewayModel:
    gateway_model = GatewayModel(llm_model=llm_model)
    session.add(gateway_model)
    session.commit()
    session.refresh(gateway_model)
    return gateway_model


def remove_gateway_model(session: Session, gateway_model: GatewayModel) -> None:
    session.delete(gateway_model)
    session.commit()


def to_listing(gateway_model: GatewayModel) -> dict:
    """One entry of the model list."""
    llm = gateway_model.llm_model
    return {
        "id": gateway_model.id,
        "model_name": llm.model_name,
        "model_description": llm.model_description,
        "provider_id": llm.provider_id,
        "provider_name": llm.provider_name,
        "external_url": llm.external_url,
        "input_cost": llm.input_cost,
        "output_cost": llm.output_cost,
        "text_reason_output_cost": llm.text_reason_output_cost,
        "hourly_cost_limit": llm.hourly_cost_limit,
        "model_types": llm.model_types,
        "input_types": llm.input_types,
        "status": llm.status.value,
    }


def list_gateway_models_cached(session: Session) -> list[dict]:
    global _cached_list
    with _cache_lock:
        if _cached_list is not None:
            return _cached_list
        generation = _cache_generation
    rows = session.scalars(
        select(GatewayModel).join(GatewayModel.llm_model).order_by(LLMModel.model_name)
    ).all()
    listing = [to_listing(row) for row in rows]
    with _cache_lock:
        if generation == _cache_generation:
            _cached_list = listing
    return listing


def cache_generation() -> int:
    """Changes whenever a GatewayModel, LLMModel or LLMProvider row does, for other caches of these tables."""
    with _cache_lock:
        return _cache_generation


def invalidate_gateway_models_cache() -> None:
    global _cached_list, _cache_generation
    with _cache_lock:
        _cached_list = None
        _cache_generation += 1


# --- Cache invalidation on any committed change to these tables ----------------

@event.listens_for(Session, "after_flush")
def _note_changes(session: Session, _flush_context) -> None:
    # In after_flush, new/dirty/deleted still describe what was just flushed.
    if any(
        isinstance(obj, (GatewayModel, LLMModel, LLMProvider)) and (obj not in session.dirty or session.is_modified(obj))
        for obj in chain(session.new, session.dirty, session.deleted)
    ):
        session.info[_CHANGED_FLAG] = True


@event.listens_for(Session, "after_commit")
def _invalidate_after_commit(session: Session) -> None:
    if session.info.pop(_CHANGED_FLAG, False):
        invalidate_gateway_models_cache()


@event.listens_for(Session, "after_rollback")
def _forget_after_rollback(session: Session) -> None:
    session.info.pop(_CHANGED_FLAG, None)
