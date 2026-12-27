"""Fills an empty llm_models table from init_files/llm_models.json.

Runs from the installer and whenever the backend starts, but only while the table is empty: after
that the admin maintains the models. Their providers are added to llm_providers. The file has the format written by POST /llm-models/export.
"""
import json
import logging
from pathlib import Path

from pydantic import TypeAdapter
from sqlalchemy.exc import IntegrityError

from ez_llm_gateway.config import APP_HOME
from ez_llm_gateway.controllers.llm_models import LLMModelImport, model_fields
from ez_llm_gateway.db.database import SessionLocal
from ez_llm_gateway.db.llm_models import import_llm_models, llm_models_exist

logger = logging.getLogger(__name__)

_FILE = Path("init_files") / "llm_models.json"
# The app home's file if there is one, otherwise the copy shipped inside the installed package.
_LOCATIONS = (APP_HOME / _FILE, Path(__file__).resolve().parent / _FILE)


def import_initial_models() -> int:
    """Import the models if llm_models is empty. Returns how many were added.

    All or nothing: if the file is missing or invalid, the error is logged and the table stays empty.
    """
    with SessionLocal() as session:
        if llm_models_exist(session):
            return 0
        path = next((p for p in _LOCATIONS if p.is_file()), None)
        if path is None:
            logger.error("llm_models is empty and %s was not found", _LOCATIONS[0])
            return 0
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            models = TypeAdapter(list[LLMModelImport]).validate_python(data)
            import_llm_models(session, [model_fields(model) for model in models])
        except (OSError, ValueError, IntegrityError) as exc:  # ValueError: bad JSON or failed validation
            logger.error("No models were imported from %s: %s", path, exc)
            return 0
        logger.info("Imported %d models from %s", len(models), path)
        return len(models)
