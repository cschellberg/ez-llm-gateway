"""Fills an empty llm_models table with commonly used online LLMs, as a head start.

The list is produced by an LLM (by default the free tier of Gemini) called through
an OpenAI-compatible endpoint with LangChain. It runs only while the table is empty: in the
background when the backend starts, or by hand with:
    python -m ez_llm_gateway.cron.llm_data_job
After that the admin maintains the models; nothing refreshes them.
"""
import logging
import sys
import threading
from typing import Literal

from langchain_openai import ChatOpenAI
from pydantic import BaseModel, ConfigDict, Field

from ez_llm_gateway.config import get_settings
from ez_llm_gateway.db.database import SessionLocal, init_db
from ez_llm_gateway.db.llm_models import llm_models_exist, merge_llm_models

logger = logging.getLogger(__name__)

# Only one fill at a time (e.g. the startup fill and a manual run).
_refresh_lock = threading.Lock()

# A refresh that takes longer than this is aborted; nothing is written and the app carries on.
REFRESH_TIMEOUT_SECONDS = 180


class LLMModelInfo(BaseModel):
    """One online model that a gateway admin could offer."""

    model_config = ConfigDict(protected_namespaces=())

    model_name: str = Field(description="Model identifier as used in API calls, e.g. 'gpt-4o-mini'")
    model_description: str = Field(description="One or two sentences: provider, strengths, typical use")
    model_url: str = Field(description="URL of the provider's official page or documentation for this model")
    input_cost: float | None = Field(
        description="Published price in USD per 1 million input tokens, e.g. 0.15; 0 if free; "
        "null if the model isn't priced per token (e.g. per image, per minute or per character)"
    )
    output_cost: float | None = Field(
        description="Published price in USD per 1 million output tokens, e.g. 0.60; 0 if free; "
        "null if the model isn't priced per token"
    )
    text_reason_output_cost: float = Field(
        description="Published price in USD per 1 million reasoning (thinking) output tokens; usually the same "
        "as output_cost for models that reason; 0 if the model doesn't reason or isn't priced per token"
    )
    model_types: list[Literal["text", "image", "audio", "video"]] = Field(
        description="Every type of output the model can produce (at least one): text, image, audio, video. "
        "Output only: a text model that accepts images as input is just text"
    )
    status: Literal["active", "inactive"] = Field(
        description="'active' if the provider currently offers it, 'inactive' if deprecated or retired"
    )


class LLMCatalog(BaseModel):
    models: list[LLMModelInfo]


SYSTEM_PROMPT = (
    "You are an expert on generative AI models offered through hosted, online APIs. "
    "You give accurate, current facts and never invent models."
)

USER_PROMPT = (
    "List the most commonly used generative AI models that are accessible online through a hosted API, "
    "from providers such as OpenAI, Anthropic, Google, Mistral, Cohere, xAI, DeepSeek, Amazon, Meta "
    "(via hosted APIs), Stability AI, ElevenLabs and Runway. Include text (chat/LLM), image, audio "
    "(speech and music) and video generation models. Exclude models that can only run locally. "
    "Return between 40 and 80 models. For each model give its API model name, a short description, "
    "the URL of its official page, its published price in USD per 1 million input and output tokens and every type of output it can produce, and mark it "
    "'inactive' if the provider has deprecated or retired it."
)


class LLMDataError(RuntimeError):
    """Raised when the model list cannot be generated."""


def generate_llm_data() -> list[dict]:
    """Ask the configured LLM for the model list and return it as plain dicts."""
    settings = get_settings()
    if not settings.llm_api_key:
        raise LLMDataError("LLM_API_KEY is not set in env/.env")

    chat = ChatOpenAI(
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        temperature=0,
        timeout=REFRESH_TIMEOUT_SECONDS,
        max_retries=0,  # a retry would not fit in the time limit
    )
    structured = chat.with_structured_output(LLMCatalog, method="json_schema")
    catalog = structured.invoke([("system", SYSTEM_PROMPT), ("human", USER_PROMPT)])
    if not isinstance(catalog, LLMCatalog) or not catalog.models:
        raise LLMDataError("The LLM returned no models")
    # A model without any output type can't be used (or stored).
    return [model.model_dump() for model in catalog.models if model.model_types]


def _generate_with_timeout(timeout: float) -> list[dict]:
    """Run generate_llm_data(), giving up after `timeout` seconds.

    The call runs in a daemon thread, so an abandoned call can't keep the process alive;
    its result is discarded. The HTTP request itself also times out after the same limit.
    """
    outcome: dict = {}

    def target() -> None:
        try:
            outcome["models"] = generate_llm_data()
        except BaseException as exc:  # handed to the caller below
            outcome["error"] = exc

    worker = threading.Thread(target=target, name="llm-data-generate", daemon=True)
    worker.start()
    worker.join(timeout)
    if worker.is_alive():
        raise LLMDataError(f"timed out after {timeout:g} seconds")
    if "error" in outcome:
        raise outcome["error"]
    return outcome["models"]


def refresh_llm_data() -> bool:
    """Generate a new model list and merge it into the llm_models table. Returns True on success.

    New models are added; existing models are only changed from active to inactive.
    Nothing is written if generation fails or takes longer than REFRESH_TIMEOUT_SECONDS.
    """
    if not _refresh_lock.acquire(blocking=False):
        logger.info("LLM data refresh already running; skipping")
        return False
    try:
        logger.info("Refreshing LLM data with model %s", get_settings().llm_model)
        models = _generate_with_timeout(REFRESH_TIMEOUT_SECONDS)
        with SessionLocal() as session:
            added, deactivated = merge_llm_models(session, models)
        logger.info(
            "LLM data refreshed: %d models received, %d added, %d deactivated", len(models), added, deactivated
        )
        return True
    except LLMDataError as exc:
        logger.error("LLM data refresh failed: %s; llm_models was left unchanged", exc)
        return False
    except Exception:
        logger.exception("LLM data refresh failed; llm_models was left unchanged")
        return False
    finally:
        _refresh_lock.release()


def _table_empty() -> bool:
    with SessionLocal() as session:
        return not llm_models_exist(session)


def fill_llm_models_if_empty() -> bool:
    """Fill llm_models from the LLM, but only if the table is empty. Returns True if it was filled."""
    if not _table_empty():
        logger.info("llm_models already has models; not asking the LLM")
        return False
    return refresh_llm_data()


def start_initial_fill() -> threading.Thread | None:
    """At startup: if llm_models is empty, fill it in a background thread (the server starts at once)."""
    if not _table_empty():
        return None
    logger.info("llm_models table is empty; filling it in the background")
    thread = threading.Thread(target=fill_llm_models_if_empty, name="llm-models-initial-fill", daemon=True)
    thread.start()
    return thread


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    init_db()
    sys.exit(0 if fill_llm_models_if_empty() or not _table_empty() else 1)
