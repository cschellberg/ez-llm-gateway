"""LLM models: the online models initially filled by the LLM data job, then maintained by the admin (llm_models table)."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ez_llm_gateway.auth import get_current_user, require_admin
from ez_llm_gateway.db import get_session
from ez_llm_gateway.db.llm_models import (
    create_llm_model,
    delete_llm_model,
    get_llm_model,
    in_gateway,
    list_active_llm_models,
    list_llm_models,
    model_name_taken,
    update_llm_model,
)
from ez_llm_gateway.db.models import LLMModel, ModelStatus

router = APIRouter(prefix="/llm-models", tags=["llm models"])


class LLMModelResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: int
    model_name: str
    model_description: str
    model_url: str
    input_cost: float | None
    output_cost: float | None
    text_reason_output_cost: float
    model_types: list[Literal["text", "image", "audio", "video"]]
    status: Literal["active", "inactive"]


class LLMModelUpdate(BaseModel):
    """All editable fields of an llm_models row (the id can't be changed). Also used to add a model."""

    model_config = ConfigDict(protected_namespaces=(), str_strip_whitespace=True)

    model_name: str = Field(min_length=1, max_length=255)
    model_description: str
    model_url: str = Field(max_length=2048)
    input_cost: float | None = Field(default=0, ge=0, description="USD per 1M input tokens; null if unknown")
    output_cost: float | None = Field(default=0, ge=0, description="USD per 1M output tokens; null if unknown")
    text_reason_output_cost: float = Field(
        default=0, ge=0, description="USD per 1M text reasoning output tokens (not covered by output_cost)"
    )
    model_types: list[Literal["text", "image", "audio", "video"]] = Field(
        min_length=1, description="Every output type the model can produce"
    )
    status: Literal["active", "inactive"]


@router.get("", response_model=list[LLMModelResponse], dependencies=[Depends(require_admin)])
def list_all_models(session: Session = Depends(get_session)) -> list[LLMModel]:
    """All models in llm_models (active and inactive), sorted by name."""
    return list_llm_models(session)


def _model_fields(body: LLMModelUpdate) -> dict:
    fields = body.model_dump()
    fields["status"] = ModelStatus(fields["status"])
    return fields


@router.post(
    "",
    response_model=LLMModelResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
def add_model(body: LLMModelUpdate, session: Session = Depends(get_session)) -> LLMModel:
    """Add a model to llm_models (the admin maintains the list after the initial LLM fill)."""
    if model_name_taken(session, body.model_name):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An LLM model with this name already exists")
    return create_llm_model(session, _model_fields(body))


@router.get("/active", response_model=list[LLMModelResponse], dependencies=[Depends(get_current_user)])
def list_active_models(session: Session = Depends(get_session)) -> list[LLMModel]:
    """Active models from llm_models, sorted by name. These are the models that can be added to the gateway."""
    return list_active_llm_models(session)


def _get_or_404(session: Session, model_id: int) -> LLMModel:
    model = get_llm_model(session, model_id)
    if model is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="LLM model not found")
    return model


@router.get("/{model_id}", response_model=LLMModelResponse, dependencies=[Depends(require_admin)])
def get_model(model_id: int, session: Session = Depends(get_session)) -> LLMModel:
    """One llm_models record."""
    return _get_or_404(session, model_id)


@router.put("/{model_id}", response_model=LLMModelResponse, dependencies=[Depends(require_admin)])
def update_model(model_id: int, body: LLMModelUpdate, session: Session = Depends(get_session)) -> LLMModel:
    """Replace the editable fields of one llm_models record, e.g. to correct what the LLM returned."""
    model = _get_or_404(session, model_id)
    if model_name_taken(session, body.model_name, exclude_id=model_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Another LLM model already has this name")
    return update_llm_model(session, model, _model_fields(body))


@router.delete("/{model_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_admin)])
def delete_model(model_id: int, session: Session = Depends(get_session)) -> None:
    """Delete an llm_models record. A model that is in the gateway must be removed from it first."""
    model = _get_or_404(session, model_id)
    if in_gateway(session, model):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The model is in the gateway; remove it from the gateway first",
        )
    delete_llm_model(session, model)
