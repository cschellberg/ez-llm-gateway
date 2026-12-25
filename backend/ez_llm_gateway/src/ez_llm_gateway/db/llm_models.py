"""Database access for the llm_models table."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ez_llm_gateway.db.models import GatewayModel, LLMModel, ModelStatus


def llm_models_exist(session: Session) -> bool:
    return session.scalar(select(LLMModel.id).limit(1)) is not None


def merge_llm_models(session: Session, models: list[dict]) -> tuple[int, int]:
    """Store a freshly generated model list. Returns (added, deactivated).

    - A model whose name isn't in the table yet is inserted.
    - An existing model is left unchanged, except that it is switched from active to
      inactive when the new list reports it as inactive.
    """
    existing = {model.model_name: model for model in session.scalars(select(LLMModel))}
    added = deactivated = 0
    for info in models:
        current = existing.get(info["model_name"])
        if current is None:
            current = LLMModel(**info)
            session.add(current)
            existing[current.model_name] = current
            added += 1
        elif info["status"] == ModelStatus.INACTIVE.value and current.status == ModelStatus.ACTIVE:
            current.status = ModelStatus.INACTIVE
            deactivated += 1
    session.commit()
    return added, deactivated


def list_active_llm_models(session: Session) -> list[LLMModel]:
    return list(
        session.scalars(
            select(LLMModel).where(LLMModel.status == ModelStatus.ACTIVE).order_by(LLMModel.model_name)
        )
    )


def get_llm_model(session: Session, model_id: int) -> LLMModel | None:
    return session.get(LLMModel, model_id)


def model_name_taken(session: Session, model_name: str, exclude_id: int | None = None) -> bool:
    query = select(LLMModel.id).where(LLMModel.model_name == model_name)
    if exclude_id is not None:
        query = query.where(LLMModel.id != exclude_id)
    return session.scalar(query.limit(1)) is not None


def create_llm_model(session: Session, fields: dict) -> LLMModel:
    model = LLMModel(**fields)
    session.add(model)
    session.commit()
    session.refresh(model)
    return model


def update_llm_model(session: Session, model: LLMModel, changes: dict) -> LLMModel:
    for field, value in changes.items():
        setattr(model, field, value)
    session.commit()
    session.refresh(model)
    return model


def in_gateway(session: Session, model: LLMModel) -> bool:
    return session.scalar(select(GatewayModel.id).where(GatewayModel.llm_model_id == model.id)) is not None


def delete_llm_model(session: Session, model: LLMModel) -> None:
    session.delete(model)
    session.commit()


def list_llm_models(session: Session) -> list[LLMModel]:
    return list(session.scalars(select(LLMModel).order_by(LLMModel.model_name)))
