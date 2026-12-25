"""The chat state graph: classify the query, pick a gateway model, answer with it.

    START -> classify -> respond -> END

- classify: on the first query of a session (or when the session's model is gone), an LLM
  decides the query's type (text, image, audio, video); the cheapest active gateway model of
  that type is chosen. Later queries in the session keep that model. A request can switch to a
  named gateway model, or requery: answer the last question again with a different model, the
  cheapest one of the same type that hasn't been queried for that question yet (queried_models).
  The model that answers becomes the session's model.
- respond: formats the conversation with a ChatPromptTemplate and calls the chosen model through
  its provider's OpenAI-compatible endpoint, recording success or failure in
  gateway_model_metrics (errors go to gateway_errors).

State is checkpointed per thread (one thread per user session), so the conversation and the
chosen model survive between requests and restarts.
"""
import logging
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, RemoveMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel
from sqlalchemy import select

from ez_llm_gateway.config import get_settings
from ez_llm_gateway.db.database import SessionLocal
from ez_llm_gateway.db.metrics import record_failure, record_success, shorten_error
from ez_llm_gateway.db.models import GatewayModel, LLMModel, ModelStatus, ModelType
from ez_llm_gateway.graph.providers import provider_base_url
from ez_llm_gateway.pricing import cheapest_first

logger = logging.getLogger(__name__)

ModelTypeName = Literal["text", "image", "audio", "video"]

MODEL_TIMEOUT_SECONDS = 120
CLASSIFIER_TIMEOUT_SECONDS = 30


class ChatError(Exception):
    """A chat request that can't be completed; status_code is the HTTP status to return.

    keep_query is True only when the chosen model was actually called and failed: the query then
    stays in the session so it can be requeried with another model. Otherwise the caller rolls
    the session back to how it was before the request.
    """

    def __init__(self, status_code: int, message: str, keep_query: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.keep_query = keep_query


class ChatState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    model_name: str | None  # the gateway model this session uses
    model_type: str | None
    # Every model queried (answered or failed) for the session's last query; reset by a new query.
    queried_models: list[str]
    # Per-request inputs (overwritten by every request):
    requested_model: str | None  # switch to this gateway model
    requery: bool  # answer the last question again with a different model


# --- Prompts ---------------------------------------------------------------------

CHAT_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", "You are a helpful assistant answering through the EZ LLM Gateway."),
        MessagesPlaceholder("messages"),
    ]
)

CLASSIFIER_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "Classify what kind of output the user's request asks for: 'text' (answers, writing, "
            "code, analysis), 'image' (generate or edit a picture), 'audio' (speech or music) or "
            "'video'. Choose 'text' unless the user clearly asks to generate media.",
        ),
        ("human", "{query}"),
    ]
)


class QueryType(BaseModel):
    model_type: ModelTypeName


def classify_query(query: str) -> ModelTypeName:
    """The output type the query asks for, decided by the configured LLM; 'text' if that fails."""
    settings = get_settings()
    if not settings.llm_api_key:
        logger.warning("LLM_API_KEY is not set; treating the query as text")
        return "text"
    try:
        classifier = ChatOpenAI(
            model=settings.llm_model,
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            temperature=0,
            timeout=CLASSIFIER_TIMEOUT_SECONDS,
            max_retries=1,
        ).with_structured_output(QueryType, method="json_schema")
        result = (CLASSIFIER_PROMPT | classifier).invoke({"query": query})
        return result.model_type
    except Exception as exc:  # classification is a convenience; never fail the chat over it
        logger.warning("Query classification failed (%s); treating the query as text", exc)
        return "text"


# --- Gateway model selection -------------------------------------------------------

def _gateway_models(session) -> list[GatewayModel]:
    return list(
        session.scalars(select(GatewayModel).join(GatewayModel.llm_model).order_by(LLMModel.model_name))
    )


def _find(models: list[GatewayModel], name: str) -> GatewayModel | None:
    return next((m for m in models if m.llm_model.model_name == name), None)


def _cheapest(models: list[GatewayModel], model_type: str, exclude: list[str] = ()) -> GatewayModel | None:
    candidates = [
        m
        for m in models
        if m.llm_model.model_type.value == model_type
        and m.llm_model.status == ModelStatus.ACTIVE
        and m.llm_model.model_name not in exclude
    ]
    ordered = cheapest_first(candidates, lambda m: (m.llm_model.input_cost, m.llm_model.output_cost))
    return ordered[0] if ordered else None


def _last_query(messages: list[AnyMessage]) -> str | None:
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            return message.text
    return None


# --- Nodes -------------------------------------------------------------------------

def classify(state: ChatState) -> dict:
    messages = state.get("messages", [])
    requested = state.get("requested_model")
    current = state.get("model_name")
    updates: dict = {}

    with SessionLocal() as session:
        models = _gateway_models(session)

        if state.get("requery"):
            query = _last_query(messages)
            if query is None:
                raise ChatError(400, "There is no earlier query in this session to requery.")
            # The old answer (if any) is replaced in respond, once the new model has answered.
            queried = list(state.get("queried_models") or [])
            if requested:
                chosen = _find(models, requested)
                if chosen is None:
                    raise ChatError(404, f"{requested} is not a gateway model.")
            else:
                model_type = state.get("model_type") or classify_query(query)
                chosen = _cheapest(models, model_type, exclude=queried)
                if chosen is None:
                    raise ChatError(
                        409,
                        f"Every active {model_type} model in the gateway has already been queried "
                        "with this question.",
                    )
            name = chosen.llm_model.model_name
            updates["queried_models"] = queried if name in queried else [*queried, name]
        else:
            if requested:
                chosen = _find(models, requested)
                if chosen is None:
                    raise ChatError(404, f"{requested} is not a gateway model.")
            elif current and (kept := _find(models, current)) is not None:
                chosen = kept  # keep the session's model
            else:
                model_type = classify_query(_last_query(messages) or "")
                chosen = _cheapest(models, model_type)
                if chosen is None:
                    raise ChatError(409, f"The gateway has no active {model_type} model for this query.")
            updates["queried_models"] = [chosen.llm_model.model_name]  # a new query starts the list

        updates["model_name"] = chosen.llm_model.model_name
        updates["model_type"] = chosen.llm_model.model_type.value
    return updates


def respond(state: ChatState) -> dict:
    model_name = state["model_name"]
    with SessionLocal() as session:
        gateway_model = next(
            (m for m in _gateway_models(session) if m.llm_model.model_name == model_name), None
        )
        if gateway_model is None:
            raise ChatError(409, f"{model_name} is no longer in the gateway.")
        if gateway_model.llm_model.model_type != ModelType.TEXT:
            raise ChatError(
                501,
                f"{model_name} is a {gateway_model.llm_model.model_type.value} model; "
                "the gateway can only answer with text models so far.",
            )
        base_url = provider_base_url(model_name)
        if base_url is None:
            # The query stays in the session (keep_query) so another model can be tried.
            raise ChatError(
                502, f"The gateway doesn't know which provider serves {model_name}.", keep_query=True
            )

        messages = state["messages"]
        # A requery answers the last question again: leave the old answer out of the prompt.
        old_answer = messages[-1] if state.get("requery") and isinstance(messages[-1], AIMessage) else None
        if old_answer is not None:
            messages = messages[:-1]

        chat_model = ChatOpenAI(
            model=model_name,
            api_key=gateway_model.model_api_key,
            base_url=base_url,
            timeout=MODEL_TIMEOUT_SECONDS,
            max_retries=1,
        )
        try:
            answer = (CHAT_PROMPT | chat_model).invoke({"messages": messages})
        except Exception as exc:
            short = shorten_error(str(exc), secret=gateway_model.model_api_key)
            record_failure(session, gateway_model.id, short)
            logger.warning("Gateway model %s failed: %s", model_name, short)
            detail = f"{model_name} failed: {short}" if short else f"{model_name} failed."
            raise ChatError(502, detail, keep_query=True) from None
        usage = answer.usage_metadata or {}
        record_success(
            session,
            gateway_model.id,
            gateway_model.llm_model_id,
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
        )

    answer.response_metadata["gateway_model"] = model_name
    # On a requery the new answer replaces the old one only now that it succeeded.
    return {"messages": [RemoveMessage(id=old_answer.id), answer] if old_answer else [answer]}


def build_chat_graph(checkpointer: BaseCheckpointSaver):
    builder = StateGraph(ChatState)
    builder.add_node("classify", classify)
    builder.add_node("respond", respond)
    builder.add_edge(START, "classify")
    builder.add_edge("classify", "respond")
    builder.add_edge("respond", END)
    return builder.compile(checkpointer=checkpointer)
