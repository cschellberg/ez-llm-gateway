"""Files the user attaches to a query: text, images and audio.

An upload (POST /chat/files) is stored next to the generated media (graph/media.py). A query's message
keeps only references to its files, in additional_kwargs["files"]; the contents are read and added when
a model is called, so they never end up in the checkpoints.
"""
import re
from dataclasses import dataclass

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage

from ez_llm_gateway.graph.media import (
    IMAGE_INPUT_TYPES,
    InputFile,
    content_part,
    find_media,
    image_type,
    store_file,
)

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TEXT_FILE_BYTES = 1024 * 1024
MAX_FILES = 5
# Google accepts requests up to 20 MB, and base64 makes files a third larger.
MAX_REQUEST_BYTES = 14 * 1024 * 1024

_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0e-\x1a\x1c-\x1f]")


class AttachmentError(ValueError):
    """A file that can't be used; the message is shown to the user."""


def _is_mp3(data: bytes) -> bool:
    return data.startswith(b"ID3") or (
        len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0 and data[1] & 0x06 == 0x02
    )


def _decode_text(data: bytes) -> str | None:
    """The text of a UTF-8, UTF-16 (with BOM) or Windows-1252 file, or None if it isn't text."""
    encodings = ["utf-16"] if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ["utf-8-sig", "cp1252"]
    for encoding in encodings:
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        return None if _CONTROL_CHARACTERS.search(text) else text
    return None


def save_attachment(user_id: int, data: bytes) -> dict[str, str]:
    """Store an uploaded file. Its type comes from its contents. Returns its file_name and mime_type."""
    if not data:
        raise AttachmentError("The file is empty.")
    mime_type = image_type(data)
    if mime_type in IMAGE_INPUT_TYPES:
        return store_file(user_id, data, mime_type)
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return store_file(user_id, data, "audio/wav")
    if _is_mp3(data):
        return store_file(user_id, data, "audio/mpeg")
    text = None if mime_type else _decode_text(data)
    if text is None:
        raise AttachmentError("Only text files, PNG, JPEG or WebP images, and MP3 or WAV audio can be attached.")
    if len(data) > MAX_TEXT_FILE_BYTES:
        raise AttachmentError(f"Text files can be at most {MAX_TEXT_FILE_BYTES // 1024**2} MB.")
    if not text.strip():
        raise AttachmentError("The file is empty.")
    return store_file(user_id, text.encode("utf-8"), "text/plain")


def resolve_attachments(user_id: int, files: list[tuple[str, str | None]]) -> list[dict[str, str]]:
    """The references to keep in a query's message, for (file_name, name) pairs of this user's files."""
    resolved, total = [], 0
    for file_name, name in files:
        found = find_media(user_id, file_name)
        if found is None:
            raise FileNotFoundError(file_name)
        path, mime_type = found
        if mime_type not in IMAGE_INPUT_TYPES and not mime_type.startswith(("text/", "audio/")):
            raise AttachmentError(f"{name or file_name} can't be attached: only text, images and audio can.")
        total += path.stat().st_size
        resolved.append({"file_name": file_name, "name": name or file_name, "mime_type": mime_type})
    if total > MAX_REQUEST_BYTES:
        raise AttachmentError(f"The files of one query can be at most {MAX_REQUEST_BYTES // 1024**2} MB together.")
    return resolved


# --- Reading them back for the model -------------------------------------------------

def attached_files(message: AnyMessage | None) -> list[dict[str, str]]:
    return (message.additional_kwargs.get("files") or []) if isinstance(message, HumanMessage) else []


def file_kind(file: dict[str, str]) -> str:
    """'text', 'image' or 'audio'."""
    return file["mime_type"].split("/")[0]


@dataclass
class _Budget:
    left: int = MAX_REQUEST_BYTES


def _read(user_id: int, file: dict[str, str], budget: _Budget) -> InputFile | None:
    """The file with its contents, or None if it is gone or no longer fits in the request."""
    found = find_media(user_id, file["file_name"])
    if found is None or (size := found[0].stat().st_size) > budget.left:
        return None
    budget.left -= size
    return InputFile(name=file.get("name") or file["file_name"], mime_type=found[1], data=found[0].read_bytes())


def _text_block(file: InputFile) -> str:
    return f'\n\nAttached file "{file.name}":\n{file.data.decode("utf-8")}'


def query_with_files(user_id: int, query: HumanMessage) -> tuple[str, list[InputFile]]:
    """One query's text, with its text files written out, and its images and audio."""
    text, media, budget = query.text, [], _Budget()
    for file in attached_files(query):
        content = _read(user_id, file, budget)
        if content is None:
            text += f'\n\n(The attached file "{file["name"]}" is no longer available.)'
        elif file_kind(file) == "text":
            text += _text_block(content)
        else:
            media.append(content)
    return text, media


def latest_image(messages: list[AnyMessage]) -> dict[str, str] | None:
    """The reference of the conversation's most recent image, generated or attached."""
    for message in reversed(messages):
        files = attached_files(message)
        if isinstance(message, AIMessage) and (media := message.response_metadata.get("media")):
            files = [media]
        for file in reversed(files):
            if file["mime_type"] in IMAGE_INPUT_TYPES:
                return file
    return None


def read_file(user_id: int, file: dict[str, str]) -> InputFile | None:
    return _read(user_id, file, _Budget())


def messages_with_files(user_id: int, messages: list[AnyMessage], can_read) -> list[AnyMessage]:
    """The conversation for a chat completions request, with the attached files' contents.

    The last query's files are always sent. Those of earlier queries are left out if the model can't
    read them (can_read(kind)) or if, counting from the newest, the request would get too large.
    """
    budget = _Budget()
    result = []
    last_query = next((m for m in reversed(messages) if isinstance(m, HumanMessage)), None)
    for message in reversed(messages):
        files = attached_files(message)
        if files:
            text, blocks = message.text, []
            for file in files:
                kind = file_kind(file)
                wanted = message is last_query or can_read(kind)
                content = _read(user_id, file, budget) if wanted else None
                if content is None:
                    text += f'\n\n(The attached file "{file["name"]}" is not included.)'
                elif kind == "text":
                    text += _text_block(content)
                else:
                    blocks.append(content_part(content))
            message = HumanMessage(
                content=[{"type": "text", "text": text}, *blocks] if blocks else text, id=message.id
            )
        result.append(message)
    return result[::-1]
