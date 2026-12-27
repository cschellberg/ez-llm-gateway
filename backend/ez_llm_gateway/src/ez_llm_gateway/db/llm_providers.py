"""Database access for the llm_providers table."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ez_llm_gateway.db.models import LLMModel, LLMProvider


def list_llm_providers(session: Session) -> list[LLMProvider]:
    return list(session.scalars(select(LLMProvider).order_by(func.lower(LLMProvider.provider_name))))


def get_llm_provider(session: Session, provider_id: int) -> LLMProvider | None:
    return session.get(LLMProvider, provider_id)


def provider_name_taken(session: Session, provider_name: str, exclude_id: int | None = None) -> bool:
    """Whether another provider has this name, ignoring case."""
    query = select(LLMProvider.id).where(func.lower(LLMProvider.provider_name) == provider_name.lower())
    if exclude_id is not None:
        query = query.where(LLMProvider.id != exclude_id)
    return session.scalar(query.limit(1)) is not None


def save_llm_provider(session: Session, provider: LLMProvider) -> LLMProvider:
    session.add(provider)
    session.commit()
    session.refresh(provider)
    return provider


def count_models(session: Session, provider: LLMProvider) -> int:
    return session.scalar(select(func.count(LLMModel.id)).where(LLMModel.provider_id == provider.id)) or 0


def delete_llm_provider(session: Session, provider: LLMProvider) -> None:
    session.delete(provider)
    session.commit()
