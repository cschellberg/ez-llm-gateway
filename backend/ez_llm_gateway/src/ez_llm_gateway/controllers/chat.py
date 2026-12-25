"""Chat endpoint: send a query through the gateway's state graph."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from langchain_core.messages import HumanMessage, RemoveMessage
from pydantic import BaseModel, Field, model_validator

from ez_llm_gateway.auth import get_current_user
from ez_llm_gateway.db.models import User
from ez_llm_gateway.graph.state_graph import ChatError

router = APIRouter(tags=["chat"])


class ChatRequest(BaseModel):
    model_config = {"protected_namespaces": ()}

    query: str | None = Field(default=None, description="The question. Leave out when requery is true.")
    session_id: str | None = Field(
        default=None,
        max_length=100,
        pattern=r"^[A-Za-z0-9_-]+$",
        description="Continue this session. Leave out to start a new one; the response returns its id.",
    )
    model_name: str | None = Field(
        default=None,
        description="Switch the session to this gateway model (for this and later queries).",
    )
    requery: bool = Field(
        default=False,
        description="Answer the session's last query again with a different model: model_name if "
        "given, otherwise the cheapest gateway model of the same type that hasn't been queried with "
        "that question yet. The model that answers becomes the session's model.",
    )

    @model_validator(mode="after")
    def _query_or_requery(self) -> "ChatRequest":
        if self.requery:
            if self.query:
                raise ValueError("Leave out query when requery is true; the last query is asked again")
            if not self.session_id:
                raise ValueError("requery needs the session_id of an existing session")
        elif not self.query or not self.query.strip():
            raise ValueError("query is required")
        return self


class ChatResponse(BaseModel):
    model_config = {"protected_namespaces": ()}

    session_id: str
    model_name: str
    model_type: str
    response: str
    queried_models: list[str] = Field(
        description="Every model queried with the last question, in order (the last one answered)."
    )


@router.post("/chat", response_model=ChatResponse)
def chat(body: ChatRequest, request: Request, user: User = Depends(get_current_user)) -> ChatResponse:
    session_id = body.session_id or uuid.uuid4().hex
    # Sessions are per user: another user's session_id opens a different, empty thread.
    config = {"configurable": {"thread_id": f"user-{user.id}:{session_id}"}}
    graph = request.app.state.chat_graph
    query = None if body.requery else HumanMessage(content=body.query.strip(), id=uuid.uuid4().hex)
    before = graph.get_state(config).values
    inputs = {
        "messages": [query] if query else [],
        "requested_model": body.model_name,
        "requery": body.requery,
    }
    try:
        state = graph.invoke(inputs, config)
    except ChatError as exc:
        # The session keeps the model that answered last, not one that failed.
        rollback = {"model_name": before.get("model_name"), "model_type": before.get("model_type")}
        if not exc.keep_query:
            # Nothing was queried: leave the session as it was before this request. (With
            # keep_query the query and queried_models stay, so another model can be tried.)
            rollback["queried_models"] = before.get("queried_models") or []
            if query:
                rollback["messages"] = [RemoveMessage(id=query.id)]
        graph.update_state(config, rollback)
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from None
    return ChatResponse(
        session_id=session_id,
        model_name=state["model_name"],
        model_type=state["model_type"],
        response=state["messages"][-1].text,
        queried_models=state.get("queried_models") or [state["model_name"]],
    )
