"""Tries one model by sending it a fixed, very simple query."""
import logging

from langchain_openai import ChatOpenAI

from ez_llm_gateway.db.metrics import shorten_error
from ez_llm_gateway.graph.media import generate_media

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 60  # for text; graph/media.py has its own limits
# In order of preference (text is the cheapest): a model with several types is tried with the first.
TEST_QUERIES = {
    "text": "Reply with the word OK.",
    "audio": "Hello.",
    "image": "A red circle on a white background.",
    "video": "A red ball rolling on a white floor.",
}


def try_model(model_name: str, model_types: list[str], api_key: str, base_url: str) -> str | None:
    """None if the model answered, otherwise a short error. Nothing is stored or counted in the metrics."""
    kind, query = next((kind, query) for kind, query in TEST_QUERIES.items() if kind in model_types)
    try:
        if kind == "text":
            ChatOpenAI(
                model=model_name, api_key=api_key, base_url=base_url, timeout=TIMEOUT_SECONDS, max_retries=0
            ).invoke(query)
        else:
            generate_media(kind, model_name, api_key, base_url, query)
    except Exception as exc:
        error = shorten_error(str(exc), secret=api_key) or type(exc).__name__
        logger.info("Test of %s failed: %s", model_name, error)
        return error
    return None
