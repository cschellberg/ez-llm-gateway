"""LLM providers: the companies whose models are in llm_models, maintained by the admin (llm_providers table)."""
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ez_llm_gateway.auth import require_admin
from ez_llm_gateway.db import get_session
from ez_llm_gateway.db.llm_providers import (
    count_models,
    delete_llm_provider,
    get_llm_provider,
    list_llm_providers,
    provider_name_taken,
    save_llm_provider,
)
from ez_llm_gateway.db.models import LLMProvider

router = APIRouter(prefix="/llm-providers", tags=["llm providers"], dependencies=[Depends(require_admin)])

class LLMProviderResponse(BaseModel):
    """The API key is deliberately left out: has_api_key tells whether there is one."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    provider_name: str
    external_url: str
    has_api_key: bool


class LLMProviderCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    provider_name: str = Field(min_length=1, max_length=255)
    external_url: str = Field(
        max_length=2048,
        pattern=r"^https?://\S+$",
        description="Base URL of the provider's OpenAI-compatible API, where its models are called, "
        "e.g. https://api.openai.com/v1",
    )
    api_key: str = Field(default="", description="The key this provider's models are called with")


class LLMProviderUpdate(LLMProviderCreate):
    api_key: str | None = Field(
        default=None, description="Leave out (or null) to keep the stored key; an empty string removes it"
    )


def _get_or_404(session: Session, provider_id: int) -> LLMProvider:
    provider = get_llm_provider(session, provider_id)
    if provider is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")
    return provider


def _check_name(session: Session, provider_name: str, exclude_id: int | None = None) -> None:
    if provider_name_taken(session, provider_name, exclude_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A provider with this name already exists")


@router.get("", response_model=list[LLMProviderResponse])
def list_providers(session: Session = Depends(get_session)) -> list[LLMProvider]:
    """All providers, sorted by name."""
    return list_llm_providers(session)


@router.post("", response_model=LLMProviderResponse, status_code=status.HTTP_201_CREATED)
def add_provider(body: LLMProviderCreate, session: Session = Depends(get_session)) -> LLMProvider:
    _check_name(session, body.provider_name)
    return save_llm_provider(session, LLMProvider(**body.model_dump()))


@router.get("/{provider_id}", response_model=LLMProviderResponse)
def get_provider(provider_id: int, session: Session = Depends(get_session)) -> LLMProvider:
    return _get_or_404(session, provider_id)


@router.put("/{provider_id}", response_model=LLMProviderResponse)
def update_provider(
    provider_id: int, body: LLMProviderUpdate, session: Session = Depends(get_session)
) -> LLMProvider:
    """Replace a provider's name and URL and, if api_key is given, its API key."""
    provider = _get_or_404(session, provider_id)
    _check_name(session, body.provider_name, exclude_id=provider_id)
    provider.provider_name = body.provider_name
    provider.external_url = body.external_url
    if body.api_key is not None:
        provider.api_key = body.api_key
    return save_llm_provider(session, provider)


@router.delete("/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_provider(provider_id: int, session: Session = Depends(get_session)) -> None:
    """Delete a provider. Its models must be deleted or moved to another provider first (409)."""
    provider = _get_or_404(session, provider_id)
    if count := count_models(session, provider):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{provider.provider_name} still has {count} LLM {'model' if count == 1 else 'models'}; "
            "delete them or change their provider first",
        )
    delete_llm_provider(session, provider)
