"""The models as the chats see them, kept in memory: those in the gateway, and what llm_models says about a model
(its provider and which files it can read), looked up by its name."""
from urllib.parse import urlsplit

from sqlalchemy import select

from ez_llm_gateway.db.database import SessionLocal
from ez_llm_gateway.db.gateway_models import cache_generation
from ez_llm_gateway.db.models import GatewayModel, LLMModel

# The models by name and the cache generation they were loaded in; loaded again after any change to them.
_loaded: tuple[int, dict[str, LLMModel]] | None = None


def llm_models_by_name() -> dict[str, LLMModel]:
    """Every model in llm_models, with its provider, by model name."""
    global _loaded
    loaded, generation = _loaded, cache_generation()  # read before the query, so a racing change isn't missed
    if loaded is None or loaded[0] != generation:
        with SessionLocal() as session:
            models = session.scalars(select(LLMModel)).all()  # the provider is joined in
            loaded = _loaded = (generation, {model.model_name: model for model in models})
    return loaded[1]


# The gateway's models, kept the same way.
_gateway: tuple[int, list[GatewayModel]] | None = None


def gateway_models() -> list[GatewayModel]:
    """The gateway's models by name, with their LLM models and providers (URL and API key included)."""
    global _gateway
    loaded, generation = _gateway, cache_generation()
    if loaded is None or loaded[0] != generation:
        with SessionLocal() as session:
            query = select(GatewayModel).join(GatewayModel.llm_model).order_by(LLMModel.model_name)
            loaded = _gateway = (generation, list(session.scalars(query)))  # both are joined in
    return loaded[1]


def infer_provider(model_name: str) -> str | None:
    """The name of the model's provider; None if the model isn't in llm_models."""
    model = llm_models_by_name().get(model_name)
    return model.provider_name if model else None


def can_read(model_name: str, kind: str) -> bool:
    """Whether the model can read files of this kind ('text', 'image' or 'audio'): it's one of its input_types.

    Text files are always fine: their contents go in the prompt.
    """
    if kind == "text":
        return True
    model = llm_models_by_name().get(model_name)
    return model is not None and kind in model.input_types


def provider_from_url(model_url: str) -> str:
    """A provider name for a model that only has the model_url of older versions: the URL's host."""
    return (urlsplit(model_url.strip()).hostname or "Unknown").removeprefix("www.")
