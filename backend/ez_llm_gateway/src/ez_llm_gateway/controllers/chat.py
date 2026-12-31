"""Chat endpoints: attach files and send a query through the gateway's state graph."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from langchain_core.messages import HumanMessage, RemoveMessage
from pydantic import BaseModel, Field, model_validator

from ez_llm_gateway.auth import get_current_user
from ez_llm_gateway.db.models import User
from ez_llm_gateway.graph.attachments import (
    MAX_FILE_BYTES,
    MAX_FILES,
    AttachmentError,
    resolve_attachments,
    save_attachment,
)
from ez_llm_gateway.graph.media import find_media
from ez_llm_gateway.graph.state_graph import ChatError

router = APIRouter(tags=["chat"])


class ChatFile(BaseModel):
    file_name: str = Field(description="The file_name that POST /chat/files returned")
    name: str | None = Field(
        default=None, max_length=255, description="What to call the file in the query, e.g. its original name"
    )


class UploadedFile(ChatFile):
    mime_type: str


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
        description="Answer with this gateway model (if it fails, the gateway tries others). Leave out to let the gateway choose: it keeps the model it "
        "chose earlier in the session, or classifies the query if there is none or the last one was named here.",
    )
    files: list[ChatFile] = Field(
        default=[],
        max_length=MAX_FILES,
        description="Files to send with the query, uploaded with POST /chat/files (its responses can be used "
        "here as they are). To modify an image, attach it and say in the query what to change; later queries "
        "can change the result further without attaching it again.",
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
            if self.query or self.files:
                raise ValueError("Leave out query and files when requery is true; the last query is asked again")
            if not self.session_id:
                raise ValueError("requery needs the session_id of an existing session")
        elif not self.query or not self.query.strip():
            raise ValueError("query is required")
        return self


class ChatResponse(BaseModel):
    model_config = {"protected_namespaces": ()}

    session_id: str
    model_name: str
    model_type: str = Field(description="The output type of this answer (one of the model's types)")
    response: str = Field(
        description="The answer's text. For image, audio and video: what the model said with it, the words "
        "spoken, or a short note."
    )
    media_url: str | None = Field(
        default=None,
        description="For image, audio and video answers: the path of the file (GET, same API key).",
    )
    media_mime_type: str | None = Field(default=None, description="MIME type of the file, e.g. image/png")
    queried_models: list[str] = Field(
        description="Every model queried with the last question, in order: the last one answered, and "
        "earlier ones failed or, after a requery, were replaced."
    )


@router.post(
    "/chat/files",
    response_model=UploadedFile,
    status_code=status.HTTP_201_CREATED,
    responses={413: {"description": "The file is too large"}, 422: {"description": "Unusable file"}},
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def upload_chat_file(
    request: Request,
    name: str | None = Query(default=None, max_length=255, description="The file's original name"),
    user: User = Depends(get_current_user),
) -> UploadedFile:
    """Upload a file to send with a query: text, an image (PNG, JPEG, WebP) or audio (MP3, WAV).

    The request body is the file itself (not a form). At most 10 MB, or 1 MB for text. The type is taken
    from the contents. Put the response in `files` of POST /chat.
    """
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_FILE_BYTES:
            raise HTTPException(
                status_code=413, detail=f"Files can be at most {MAX_FILE_BYTES // 1024**2} MB."
            )
    try:
        saved = await run_in_threadpool(save_attachment, user.id, bytes(data))
    except AttachmentError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return UploadedFile(name=name or saved["file_name"], **saved)


@router.post("/chat", response_model=ChatResponse)
def chat(body: ChatRequest, request: Request, user: User = Depends(get_current_user)) -> ChatResponse:
    """Answer a query. If the model fails, the next cheapest suitable gateway model is tried, until one answers.

    `502` means that every suitable model failed; the query then stays in the session for a requery.
    """
    session_id = body.session_id or uuid.uuid4().hex
    # Sessions are per user: another user's session_id opens a different, empty thread.
    config = {"configurable": {"thread_id": f"user-{user.id}:{session_id}", "user_id": user.id}}
    graph = request.app.state.chat_graph
    try:
        files = resolve_attachments(user.id, [(file.file_name, file.name) for file in body.files])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"File not found: {exc}") from None
    except AttachmentError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    query = None
    if not body.requery:
        query = HumanMessage(
            content=body.query.strip(), id=uuid.uuid4().hex, additional_kwargs={"files": files} if files else {}
        )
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
        rollback = {
            "model_name": before.get("model_name"),
            "model_type": before.get("model_type"),
            "model_picked": before.get("model_picked") or False,
        }
        if not exc.keep_query:
            # Nothing was queried: leave the session as it was before this request. (With
            # keep_query the query and queried_models stay, so another model can be tried.)
            rollback["queried_models"] = before.get("queried_models") or []
            if query:
                rollback["messages"] = [RemoveMessage(id=query.id)]
        graph.update_state(config, rollback)
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from None
    answer = state["messages"][-1]
    media = answer.response_metadata.get("media")
    return ChatResponse(
        session_id=session_id,
        model_name=state["model_name"],
        model_type=state["model_type"],
        response=answer.text,
        media_url=f"/chat/media/{media['file_name']}" if media else None,
        media_mime_type=media["mime_type"] if media else None,
        queried_models=state.get("queried_models") or [state["model_name"]],
    )


@router.get("/chat/media/{file_name}", response_class=FileResponse)
def chat_media(file_name: str, user: User = Depends(get_current_user)) -> FileResponse:
    """A file from the caller's own chats: generated (media_url of POST /chat) or uploaded."""
    found = find_media(user.id, file_name)
    if found is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    path, mime_type = found
    return FileResponse(path, media_type=mime_type, headers={"X-Content-Type-Options": "nosniff"})
