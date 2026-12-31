"""The chat state graph: classify the query, pick a gateway model, answer with it.

    START -> classify -> respond -> END
                          |  ^
                (failed)  v  |
                        fallback

- classify: on the first query of a session (or when the session's model is gone), an LLM
  decides the query's type (text, image, audio, video); the cheapest active gateway model that
  can produce that type is chosen (a model can have several types). Later queries in the session keep that model. A request can name
  the gateway model to use (the user's pick); the next request that names none is classified afresh.
  Or it can requery: answer the last question again with a different model, the
  cheapest one of the same type that hasn't been queried for that question yet (queried_models).
  The model that answers becomes the session's model.
  A model with several types is kept too, but each query is classified to pick the type to answer with.
  A query with attached files (graph/attachments.py) is always classified, and the session's model is
  kept only if it can produce that type and read the files.
- respond: for text, formats the conversation with a ChatPromptTemplate and calls the chosen model
  through its provider's OpenAI-compatible endpoint; for image, audio and video, generates a file
  (graph/media.py) that the answer refers to. Either way it pushes the outcome to
  the thread that saves it in gateway_response (db/response_writer.py).
- fallback: when the model failed or can't be called, picks the next one for respond: the cheapest active
  model of the same type that can read the files and hasn't been queried with this question yet. This also
  applies to a model the user picked. Only when none is left does the request fail.

State is checkpointed per thread (one thread per user session), so the conversation and the
chosen model survive between requests. The checkpoints are in memory: a restart clears them.
"""
import logging
from collections.abc import Sequence
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, RemoveMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel

from ez_llm_gateway.config import get_settings
from ez_llm_gateway.db.metrics import shorten_error
from ez_llm_gateway.db.models import GatewayModel, ModelStatus
from ez_llm_gateway.db.response_writer import push_response
from ez_llm_gateway.graph.attachments import (
    attached_files,
    file_kind,
    latest_image,
    messages_with_files,
    query_with_files,
    read_file,
)
from ez_llm_gateway.graph.media import InputFile, generate_media, needs_script, save_media
from ez_llm_gateway.graph.providers import can_read, gateway_models
from ez_llm_gateway.pricing import cheapest_first

logger = logging.getLogger(__name__)

ModelTypeName = Literal["text", "image", "audio", "video"]

MODEL_TIMEOUT_SECONDS = 120
CLASSIFIER_TIMEOUT_SECONDS = 30


class ChatError(Exception):
    """A chat request that can't be completed; status_code is the HTTP status to return.

    keep_query is True only when every suitable model failed or couldn't be called: the query then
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
    model_picked: bool  # model_name was named by the user, not chosen by the gateway
    # Every model queried (answered or failed) for the session's last query; reset by a new query.
    queried_models: list[str]
    errors: list[str]  # why the models tried in this request failed; emptied when one answers
    # Per-request inputs (overwritten by every request):
    requested_model: str | None  # answer with this gateway model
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


def classify_query(
    query: str, previous_type: str | None = None, files: Sequence[dict[str, str]] = ()
) -> ModelTypeName:
    """The output type the query asks for, decided by the configured LLM; 'text' if that fails.

    previous_type is the type of the session's last answer, for follow-ups like "make it darker"; files
    are the ones attached to the query.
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
        if files:
            names = ", ".join(f"{file['name']} ({file_kind(file)})" for file in files)
            context += (
                f" The user attached these files: {names}. Changing a picture or making a new one from it is "
                "'image'; describing, transcribing, summarizing or answering questions about a file is 'text'."
            )
        classifier = _helper_llm().with_structured_output(QueryType, method="json_schema")
        result = (CLASSIFIER_PROMPT | classifier).invoke({"query": query, "context": context})
        return result.model_type
    except Exception as exc:  # classification is a convenience; never fail the chat over it
        logger.warning("Query classification failed (%s); treating the query as text", exc)
        return "text"


# --- Media answers ------------------------------------------------------------------

def _media_request(
    kind: str, model_name: str, messages: list[AnyMessage], user_id: int
) -> tuple[str, list[InputFile]]:
    """The prompt and input files for the last query, preceded by the session's earlier queries so that
    follow-ups make sense. For an image without one attached, the conversation's latest image goes along,
    so that it can be modified further."""
    queries = [message for message in messages if isinstance(message, HumanMessage)]
    prompt, files = query_with_files(user_id, queries[-1])
    if len(queries) > 1:
        earlier = "\n".join(f"- {query.text}" for query in queries[:-1])
        prompt = (
            f"Earlier requests in this conversation, for context only:\n{earlier}\n\n"
            f"Fulfil this request now:\n{prompt}"
        )
    if kind == "image" and not files and can_read(model_name, "image"):
        latest = latest_image(messages)
        image = read_file(user_id, latest) if latest else None
        if image is not None:
            files = [image]
            prompt += (
                "\n\n(The attached image is the latest one in this conversation. If the request is to change "
                "it or refers to it, work from it; otherwise ignore it.)"
            )
    return prompt, files


def _speech_script(messages: list[AnyMessage], user_id: int) -> str:
    """The words to say for the last query, written by the configured LLM; the query itself if that fails."""
    query = _last_query(messages) or ""
    if not get_settings().llm_api_key:
        return query
    try:
        helper = get_settings().llm_model
        prepared = messages_with_files(user_id, messages, lambda kind: can_read(helper, kind))
        return (SCRIPT_PROMPT | _helper_llm()).invoke({"messages": prepared}).text.strip() or query
    except Exception as exc:
        logger.warning("Writing the speech script failed (%s); reading the query aloud", exc)
        return query


def _media_answer(
    kind: str, model_name: str, api_key: str, base_url: str, messages: list[AnyMessage], user_id: int
) -> AIMessage:
    """Generate an image, audio clip or video and store it; the message refers to the file."""
    script, files = None, []
    if kind == "audio" and needs_script(model_name):
        script = prompt = _speech_script(messages, user_id)
    else:
        prompt, files = _media_request(kind, model_name, messages, user_id)
    media = generate_media(kind, model_name, api_key, base_url, prompt, files)
    return AIMessage(
        content=media.text or script or f"Generated {kind}.",
        usage_metadata=media.usage or None,
        response_metadata={"media": save_media(user_id, media)},
    )


# --- Gateway model selection -------------------------------------------------------

def _find(models: list[GatewayModel], name: str) -> GatewayModel | None:
    return next((m for m in models if m.llm_model.model_name == name), None)


def _reads(model: GatewayModel, model_type: str, files: Sequence[dict[str, str]]) -> bool:
    """Whether the model can work from these files to answer with this type."""
    name = model.llm_model.model_name
    if model_type == "audio" and needs_script(name):
        return True  # it only gets the words to say, which LLM_MODEL writes from the files
    return all(can_read(name, file_kind(file)) for file in files)


def _no_model(model_type: str, files: Sequence[dict[str, str]]) -> str:
    kinds = " and ".join(sorted({file_kind(file) for file in files} - {"text"}))
    reading = f" that can read {kinds} files" if kinds else ""
    return f"The gateway has no active {model_type} model{reading} for this query."


def _cheapest(
    models: list[GatewayModel],
    model_type: str,
    exclude: Sequence[str] = (),
    files: Sequence[dict[str, str]] = (),
) -> GatewayModel | None:
    candidates = [
        m
        for m in models
        if model_type in m.llm_model.model_types
        and m.llm_model.status == ModelStatus.ACTIVE
        and m.llm_model.model_name not in exclude
        and _reads(m, model_type, files)
    ]
    ordered = cheapest_first(candidates, lambda m: (m.llm_model.input_cost, m.llm_model.output_cost))
    return ordered[0] if ordered else None


def _choose(
    models: list[GatewayModel], model_type: str, messages: list[AnyMessage], exclude: Sequence[str] = ()
) -> GatewayModel | None:
    """The cheapest model that can answer the last query. For an image in a conversation that already has
    one, preferably a model that can modify it."""
    files = attached_files(_last_query_message(messages))
    if model_type == "image":
        if isinstance(messages[-1], AIMessage):
            messages = messages[:-1]  # the answer that a requery replaces
        latest = latest_image(messages)
        if latest and (chosen := _cheapest(models, model_type, exclude, [*files, latest])):
            return chosen
    return _cheapest(models, model_type, exclude, files)


def _type_for(model: GatewayModel, wanted: str | None) -> str:
    """The type to answer with: the wanted one if the model can produce it, else the model's first."""
    types = model.llm_model.model_types
    return wanted if wanted in types else types[0]


def _last_query_message(messages: list[AnyMessage]) -> HumanMessage | None:
    return next((m for m in reversed(messages) if isinstance(m, HumanMessage)), None)


def _last_query(messages: list[AnyMessage]) -> str | None:
    message = _last_query_message(messages)
    return message.text if message else None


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
    updates: dict = {"errors": []}
    model_type = state.get("model_type")  # the session's type so far
    files = attached_files(_last_query_message(messages))

    models = gateway_models()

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
            model_type = model_type or classify_query(query, files=files)
            chosen = _choose(models, model_type, messages, exclude=queried)
            if chosen is None:
                raise ChatError(
                    409,
                    f"Every active {model_type} model in the gateway "
                    f"{'that can read the attached files ' if files else ''}"
                    "has already been queried with this question.",
                )
        name = chosen.llm_model.model_name
        updates["queried_models"] = queried if name in queried else [*queried, name]
    else:
        if requested:
            chosen = _find(models, requested)
            if chosen is None:
                raise ChatError(404, f"{requested} is not a gateway model.")
            if len(chosen.llm_model.model_types) > 1:
                model_type = classify_query(_last_query(messages) or "", model_type, files)
        else:
            kept = None if state.get("model_picked") or not current else _find(models, current)
            if kept is None or files or len(kept.llm_model.model_types) > 1:
                model_type = classify_query(_last_query(messages) or "", model_type, files)
            if kept is not None and (
                not files or (model_type in kept.llm_model.model_types and _reads(kept, model_type, files))
            ):
                chosen = kept  # keep the model the gateway chose for the session
            else:
                chosen = _choose(models, model_type, messages)
            if chosen is None:
                raise ChatError(409, _no_model(model_type, files))
        updates["queried_models"] = [chosen.llm_model.model_name]  # a new query starts the list

    updates["model_name"] = chosen.llm_model.model_name
    updates["model_picked"] = bool(requested)
    updates["model_type"] = _type_for(chosen, model_type)
    return updates


def respond(state: ChatState, config: RunnableConfig) -> dict:
    model_name = state["model_name"]
    gateway_model = _find(gateway_models(), model_name)
    if gateway_model is None:
        raise ChatError(409, f"{model_name} is no longer in the gateway.")
    provider = gateway_model.llm_model.provider
    base_url, api_key = provider.external_url, provider.api_key
    errors = state.get("errors") or []
    missing = "external URL" if not base_url else "API key" if not api_key else None
    if missing:
        detail = f"{model_name} can't be called: no {missing} is stored for its provider {provider.provider_name}."
        logger.warning(detail)
        return {"errors": [*errors, detail]}

    messages = state["messages"]
    # A requery answers the last question again: leave the old answer out of the prompt.
    old_answer = messages[-1] if state.get("requery") and isinstance(messages[-1], AIMessage) else None
    if old_answer is not None:
        messages = messages[:-1]

    kind = state["model_type"]
    user_id = config["configurable"]["user_id"]
    try:
        if kind == "text":
            chat_model = ChatOpenAI(
                model=model_name,
                api_key=api_key,
                base_url=base_url,
                timeout=MODEL_TIMEOUT_SECONDS,
                max_retries=1,
            )
            prepared = messages_with_files(user_id, messages, lambda file: can_read(model_name, file))
            answer = (CHAT_PROMPT | chat_model).invoke({"messages": prepared})
        else:
            answer = _media_answer(
                kind, model_name, api_key, base_url, messages, user_id
            )
    except Exception as exc:
        short = shorten_error(str(exc), secret=api_key)
        push_response(gateway_model.llm_model_id, successful=False, error=short)
        logger.warning("Gateway model %s failed: %s", model_name, short)
        detail = f"{model_name} failed: {short}" if short else f"{model_name} failed."
        return {"errors": [*errors, detail]}
    push_response(
        gateway_model.llm_model_id,
        successful=True,
        **token_counts(answer.usage_metadata),
    )

    answer.response_metadata["gateway_model"] = model_name
    # On a requery the new answer replaces the old one only now that it succeeded.
    return {"messages": [RemoveMessage(id=old_answer.id), answer] if old_answer else [answer], "errors": []}


def fallback(state: ChatState) -> dict:
    """Choose the next model after one failed. The answer's type stays the same."""
    model_type, queried = state["model_type"], state["queried_models"]
    chosen = _choose(gateway_models(), model_type, state["messages"], exclude=queried)
    if chosen is None:
        errors = state["errors"]
        # The query stays in the session, so that it can still be sent to a model of the user's choice.
        prefix = f"All {len(errors)} models tried failed. " if len(errors) > 1 else ""
        raise ChatError(502, prefix + " ".join(errors), keep_query=True)
    name = chosen.llm_model.model_name
    logger.info("Trying %s next", name)
    return {"model_name": name, "model_picked": False, "queried_models": [*queried, name]}


def _after_respond(state: ChatState) -> str:
    return "fallback" if state.get("errors") else END


def build_chat_graph(checkpointer: BaseCheckpointSaver):
    builder = StateGraph(ChatState)
    builder.add_node("classify", classify)
    builder.add_node("respond", respond)
    builder.add_edge(START, "classify")
    builder.add_edge("classify", "respond")
    builder.add_node("fallback", fallback)
    builder.add_conditional_edges("respond", _after_respond, ["fallback", END])
    builder.add_edge("fallback", "respond")
    # Each failed model takes two steps; the loop ends by itself, since no model is tried twice.
    return builder.compile(checkpointer=checkpointer).with_config(recursion_limit=1000)
