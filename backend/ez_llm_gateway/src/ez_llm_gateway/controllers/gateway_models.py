"""Gateway models: the models (from llm_models) that the admin makes available through the gateway."""
from datetime import datetime, time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ez_llm_gateway.auth import get_current_user, require_admin
from ez_llm_gateway.db import get_session
from ez_llm_gateway.db.gateway_models import (
    add_gateway_model,
    get_gateway_model_by_name,
    get_llm_model_by_name,
    list_gateway_models_cached,
    remove_gateway_model,
    to_listing,
)
from ez_llm_gateway.db.metrics import list_gateway_errors, list_gateway_metrics
from ez_llm_gateway.db.models import ModelStatus

router = APIRouter(prefix="/gateway-models", tags=["gateway models"])


class AddGatewayModelRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    model_name: str = Field(min_length=1, description="model_name of an active model in llm_models")


class GatewayModelResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: int
    model_name: str
    model_description: str
    provider_id: int
    provider_name: str
    external_url: str = Field(description="Base URL of the provider's API")
    input_cost: float | None
    output_cost: float | None
    text_reason_output_cost: float
    model_types: list[Literal["text", "image", "audio", "video"]]
    input_types: list[Literal["text", "image", "audio"]]
    status: Literal["active", "inactive"]


@router.get("", response_model=list[GatewayModelResponse], dependencies=[Depends(get_current_user)])
def list_models(session: Session = Depends(get_session)) -> list[dict]:
    return list_gateway_models_cached(session)


class GatewayModelMetricsResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    model_name: str
    successful_invocations: int
    failed_invocations: int
    error_count: int = Field(description="Number of rows in gateway_errors for this model")
    daily_cost: float | None = Field(
        description="USD since `since`: input tokens x input_cost + output tokens x output_cost "
        "+ text reasoning output tokens x text_reason_output_cost (costs are per 1M tokens); null if tokens were used at an unknown cost"
    )


class GatewayErrorResponse(BaseModel):
    id: int
    error_message: str
    created_at: datetime


@router.get(
    "/metrics",
    response_model=list[GatewayModelMetricsResponse],
    dependencies=[Depends(require_admin)],
)
def list_metrics(
    since: datetime | None = Query(
        default=None,
        description="Start of the daily cost period, e.g. the caller's local midnight as ISO 8601 "
        "with its offset. Default: midnight in the server's local time zone.",
    ),
    session: Session = Depends(get_session),
) -> list[dict]:
    """Invocation and error counts and the daily cost of every gateway model (for the admin dashboard)."""
    if since is None:
        since = datetime.combine(datetime.now().date(), time()).astimezone()
    return list_gateway_metrics(session, since)


@router.get(
    "/errors",
    response_model=list[GatewayErrorResponse],
    dependencies=[Depends(require_admin)],
)
def list_errors(
    model_name: str = Query(min_length=1, description="model_name of a gateway model"),
    session: Session = Depends(get_session),
) -> list[dict]:
    """All recorded errors of one gateway model, newest first."""
    gateway_model = get_gateway_model_by_name(session, model_name)
    if gateway_model is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model is not in the gateway")
    return list_gateway_errors(session, gateway_model.id)


@router.post(
    "",
    response_model=GatewayModelResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
def add_model(body: AddGatewayModelRequest, session: Session = Depends(get_session)) -> dict:
    llm_model = get_llm_model_by_name(session, body.model_name)
    if llm_model is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found in llm_models")
    if llm_model.status != ModelStatus.ACTIVE:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only active models can be added")
    if get_gateway_model_by_name(session, body.model_name) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Model is already in the gateway")
    if not llm_model.provider.api_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"No API key is stored for the provider {llm_model.provider_name}; add it to the provider first",
        )
    return to_listing(add_gateway_model(session, llm_model))


@router.delete(
    "/{model_name:path}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_admin)],
)
def remove_model(model_name: str, session: Session = Depends(get_session)) -> None:
    gateway_model = get_gateway_model_by_name(session, model_name)
    if gateway_model is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model is not in the gateway")
    remove_gateway_model(session, gateway_model)
