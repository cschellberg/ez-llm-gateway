"""EZ LLM Gateway - FastAPI application.

Run from the project root:
    python src/main.py
    uvicorn ez_llm_gateway.app:app --reload
"""
import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI
from langgraph.checkpoint.sqlite import SqliteSaver

from ez_llm_gateway import __version__
from ez_llm_gateway.config import CHECKPOINT_DB_PATH, get_settings
from ez_llm_gateway.controllers.authorization import router as authorization_router
from ez_llm_gateway.controllers.chat import router as chat_router
from ez_llm_gateway.controllers.gateway_models import router as gateway_models_router
from ez_llm_gateway.controllers.health_controller import router as health_router
from ez_llm_gateway.controllers.llm_models import router as llm_models_router
from ez_llm_gateway.controllers.llm_providers import router as llm_providers_router
from ez_llm_gateway.db import init_db
from ez_llm_gateway.graph.state_graph import build_chat_graph
from ez_llm_gateway.initial_models import import_initial_models


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    import_initial_models()  # only if llm_models is empty
    # Chat session memory: LangGraph checkpoints in their own SQLite file.
    CHECKPOINT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    checkpoint_conn = sqlite3.connect(CHECKPOINT_DB_PATH, check_same_thread=False)  # SqliteSaver locks
    app.state.chat_graph = build_chat_graph(SqliteSaver(checkpoint_conn))
    try:
        yield
    finally:
        checkpoint_conn.close()


app = FastAPI(
    title=get_settings().app_name,
    version=__version__,
    description="A simple, unified gateway for interacting with large language models.",
    lifespan=lifespan,
)
app.include_router(health_router)
app.include_router(authorization_router)
app.include_router(gateway_models_router)
app.include_router(llm_models_router)
app.include_router(llm_providers_router)
app.include_router(chat_router)
