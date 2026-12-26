"""Database access for the llm_models table."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ez_llm_gateway.db.models import GatewayModel, LLMModel, ModelStatus


def llm_models_exist(session: Session) -> bool:
    return session.scalar(select(LLMModel.id).limit(1)) is not None


def add_llm_models(session: Session, models: list[dict]) -> None:
    """Add several models in one transaction."""
    session.add_all([LLMModel(**{**fields, "status": ModelStatus(fields["status"])}) for fields in models])
    session.commit()


def import_llm_models(session: Session, models: list[dict]) -> tuple[int, int]:
    """Add the models whose name is new and update the others, in one transaction. Returns (added, updated).

    Updating changes only the fields given. Models that aren't in the list are left alone.
    """
    existing = {model.model_name: model for model in session.scalars(select(LLMModel))}
    added = 0
    for fields in models:
        current = existing.get(fields["model_name"])
        if current is None:
            session.add(LLMModel(**fields))
            added += 1
        else:
            for field, value in fields.items():
                setattr(current, field, value)
    session.commit()
    return added, len(models) - added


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
