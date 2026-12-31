"""EZ LLM Gateway - FastAPI application.

Run from the project root:
    python src/main.py
    uvicorn ez_llm_gateway.app:app --reload
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from langgraph.checkpoint.memory import InMemorySaver

from ez_llm_gateway import __version__
from ez_llm_gateway.config import get_settings
from ez_llm_gateway.controllers.authorization import router as authorization_router
from ez_llm_gateway.controllers.chat import router as chat_router
from ez_llm_gateway.controllers.gateway_models import router as gateway_models_router
from ez_llm_gateway.controllers.health_controller import router as health_router
from ez_llm_gateway.controllers.llm_models import router as llm_models_router
from ez_llm_gateway.controllers.llm_providers import router as llm_providers_router
from ez_llm_gateway.db import init_db
from ez_llm_gateway.db.response_writer import start_response_writer, stop_response_writer
from ez_llm_gateway.graph.state_graph import build_chat_graph
from ez_llm_gateway.initial_models import import_initial_models
from ez_llm_gateway.report_scheduler import start_report_scheduler, stop_report_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    import_initial_models()  # only if llm_models is empty
    # Chat sessions are kept in memory only: they end when the backend stops.
    app.state.chat_graph = build_chat_graph(InMemorySaver())
    start_response_writer()
    start_report_scheduler()
    try:
        yield
    finally:
        stop_report_scheduler()
        stop_response_writer()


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
