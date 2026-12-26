"""The chat state graph: classify the query, pick a gateway model, answer with it.

    START -> classify -> respond -> END

- classify: on the first query of a session (or when the session's model is gone), an LLM
  decides the query's type (text, image, audio, video); the cheapest active gateway model that
  can produce that type is chosen (a model can have several types). Later queries in the session keep that model. A request can switch to a
  named gateway model, or requery: answer the last question again with a different model, the
  cheapest one of the same type that hasn't been queried for that question yet (queried_models).
  The model that answers becomes the session's model.
  A model with several types is kept too, but each query is classified to pick the type to answer with.
- respond: for text, formats the conversation with a ChatPromptTemplate and calls the chosen model
  through its provider's OpenAI-compatible endpoint; for image, audio and video, generates a file
  (graph/media.py) that the answer refers to. Either way it records success or failure in
  gateway_model_metrics (errors go to gateway_errors).

State is checkpointed per thread (one thread per user session), so the conversation and the
chosen model survive between requests and restarts.
"""
import logging
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, RemoveMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel
from sqlalchemy import select

from ez_llm_gateway.config import get_settings
from ez_llm_gateway.db.database import SessionLocal
from ez_llm_gateway.db.metrics import record_failure, record_success, shorten_error
from ez_llm_gateway.db.models import GatewayModel, LLMModel, ModelStatus
from ez_llm_gateway.graph.media import generate_media, needs_script, save_media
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
    model_type: str | None  # the output type being answered with, one of the model's types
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
            "'video'. Choose 'text' unless the user clearly asks to generate media.{context}",
        ),
        ("human", "{query}"),
    ]
)


SCRIPT_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "The user wants to hear something. Write exactly the words a text-to-speech voice should say to "
            "fulfil the user's last request, and nothing else: no introduction, headings, markdown or stage "
            "directions. If the user gives the words to say, use them unchanged.",
        ),
        MessagesPlaceholder("messages"),
    ]
)


class QueryType(BaseModel):
    model_type: ModelTypeName


def _helper_llm() -> ChatOpenAI:
    """The configured LLM (LLM_MODEL), used for the gateway's own small tasks."""
    settings = get_settings()
    return ChatOpenAI(
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        temperature=0,
        timeout=CLASSIFIER_TIMEOUT_SECONDS,
        max_retries=1,
    )


def classify_query(query: str, previous_type: str | None = None) -> ModelTypeName:
    """The output type the query asks for, decided by the configured LLM; 'text' if that fails.

    previous_type is the type of the session's last answer, for follow-ups like "make it darker".
    """
    settings = get_settings()
    if not settings.llm_api_key:
        logger.warning("LLM_API_KEY is not set; treating the query as text")
        return "text"
    try:
        context = ""
        if previous_type and previous_type != "text":
            context = (
                f" The previous answer in this conversation was of type '{previous_type}': a request to "
                "change or redo it has the same type."
            )
        classifier = _helper_llm().with_structured_output(QueryType, method="json_schema")
        result = (CLASSIFIER_PROMPT | classifier).invoke({"query": query, "context": context})
        return result.model_type
    except Exception as exc:  # classification is a convenience; never fail the chat over it
        logger.warning("Query classification failed (%s); treating the query as text", exc)
        return "text"


# --- Media answers ------------------------------------------------------------------

def _media_prompt(messages: list[AnyMessage]) -> str:
    """The last query, preceded by the session's earlier ones so that follow-ups make sense."""
    queries = [message.text for message in messages if isinstance(message, HumanMessage)]
    if len(queries) < 2:
        return queries[-1]
    earlier = "\n".join(f"- {query}" for query in queries[:-1])
    return (
        f"Earlier requests in this conversation, for context only:\n{earlier}\n\n"
        f"Fulfil this request now:\n{queries[-1]}"
    )


def _speech_script(messages: list[AnyMessage]) -> str:
    """The words to say for the last query, written by the configured LLM; the query itself if that fails."""
    query = _last_query(messages) or ""
    if not get_settings().llm_api_key:
        return query
    try:
        return (SCRIPT_PROMPT | _helper_llm()).invoke({"messages": messages}).text.strip() or query
    except Exception as exc:
        logger.warning("Writing the speech script failed (%s); reading the query aloud", exc)
        return query


def _media_answer(
    kind: str, model_name: str, api_key: str, base_url: str, messages: list[AnyMessage], user_id: int
) -> AIMessage:
    """Generate an image, audio clip or video and store it; the message refers to the file."""
    script = _speech_script(messages) if kind == "audio" and needs_script(model_name) else None
    media = generate_media(kind, model_name, api_key, base_url, script or _media_prompt(messages))
    return AIMessage(
        content=media.text or script or f"Generated {kind}.",
        usage_metadata=media.usage or None,
        response_metadata={"media": save_media(user_id, media)},
    )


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
        if model_type in m.llm_model.model_types
        and m.llm_model.status == ModelStatus.ACTIVE
        and m.llm_model.model_name not in exclude
    ]
    ordered = cheapest_first(candidates, lambda m: (m.llm_model.input_cost, m.llm_model.output_cost))
    return ordered[0] if ordered else None


def _type_for(model: GatewayModel, wanted: str | None) -> str:
    """The type to answer with: the wanted one if the model can produce it, else the model's first."""
    types = model.llm_model.model_types
    return wanted if wanted in types else types[0]


def _last_query(messages: list[AnyMessage]) -> str | None:
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            return message.text
    return None


def token_counts(usage: dict | None) -> dict[str, int | None]:
    """The token counts to record for an answer, from its usage_metadata.

    output_tokens and text_reasoning_output_tokens never overlap, so each can be priced on its own.
    Providers differ: some (e.g. OpenAI) include the reasoning tokens in the output tokens and report
    them as a detail; others (e.g. Gemini) leave them out, so they show up only in the total. A
    provider that includes them without reporting them has them in output_tokens.
    """
    if not usage:
        return {"input_tokens": None, "output_tokens": None, "text_reasoning_output_tokens": None}
    input_tokens = usage.get("input_tokens") or 0
    output_tokens = usage.get("output_tokens") or 0
    # The key has a prefix for some service tiers, e.g. "flex_reasoning".
    reasoning = sum(
        n or 0 for key, n in (usage.get("output_token_details") or {}).items() if key.endswith("reasoning")
    )
    not_in_output = (usage.get("total_tokens") or 0) - input_tokens - output_tokens
    if not_in_output > 0:
        reasoning = reasoning or not_in_output
    else:
        reasoning = min(reasoning, output_tokens)
        output_tokens -= reasoning
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "text_reasoning_output_tokens": reasoning,
    }


# --- Nodes -------------------------------------------------------------------------

def classify(state: ChatState) -> dict:
    messages = state.get("messages", [])
    requested = state.get("requested_model")
    current = state.get("model_name")
    updates: dict = {}
    model_type = state.get("model_type")  # the session's type so far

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
                model_type = model_type or classify_query(query)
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
                if len(chosen.llm_model.model_types) > 1:
                    model_type = classify_query(_last_query(messages) or "", model_type)
            elif current and (kept := _find(models, current)) is not None:
                chosen = kept  # keep the session's model
                if len(kept.llm_model.model_types) > 1:
                    model_type = classify_query(_last_query(messages) or "", model_type)
            else:
                model_type = classify_query(_last_query(messages) or "")
                chosen = _cheapest(models, model_type)
                if chosen is None:
                    raise ChatError(409, f"The gateway has no active {model_type} model for this query.")
            updates["queried_models"] = [chosen.llm_model.model_name]  # a new query starts the list

        updates["model_name"] = chosen.llm_model.model_name
        updates["model_type"] = _type_for(chosen, model_type)
    return updates


def respond(state: ChatState, config: RunnableConfig) -> dict:
    model_name = state["model_name"]
    with SessionLocal() as session:
        gateway_model = next(
            (m for m in _gateway_models(session) if m.llm_model.model_name == model_name), None
        )
        if gateway_model is None:
            raise ChatError(409, f"{model_name} is no longer in the gateway.")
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

        kind = state["model_type"]
        try:
            if kind == "text":
                chat_model = ChatOpenAI(
                    model=model_name,
                    api_key=gateway_model.model_api_key,
                    base_url=base_url,
                    timeout=MODEL_TIMEOUT_SECONDS,
                    max_retries=1,
                )
                answer = (CHAT_PROMPT | chat_model).invoke({"messages": messages})
            else:
                user_id = config["configurable"]["user_id"]
                answer = _media_answer(
                    kind, model_name, gateway_model.model_api_key, base_url, messages, user_id
                )
        except Exception as exc:
            short = shorten_error(str(exc), secret=gateway_model.model_api_key)
            record_failure(session, gateway_model.id, short)
            logger.warning("Gateway model %s failed: %s", model_name, short)
            detail = f"{model_name} failed: {short}" if short else f"{model_name} failed."
            raise ChatError(502, detail, keep_query=True) from None
        record_success(
            session,
            gateway_model.id,
            gateway_model.llm_model_id,
            **token_counts(answer.usage_metadata),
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
