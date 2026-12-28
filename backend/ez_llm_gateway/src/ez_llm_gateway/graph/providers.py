"""What the llm_models table says about a model, looked up by its name: its provider and which files it can read."""
from urllib.parse import urlsplit

from sqlalchemy import select

from ez_llm_gateway.db.database import SessionLocal
from ez_llm_gateway.db.gateway_models import cache_generation
from ez_llm_gateway.db.models import LLMModel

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
