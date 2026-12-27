"""Image, audio and video answers: calls the provider and stores the generated file.

- Google models use the Gemini Interactions API, the one Google API that covers images, speech and
  video and reports token usage (its OpenAI-compatible endpoint has no speech or current video models).
- Every other provider is called through the OpenAI images and audio endpoints. OpenAI's video API
  was shut down in September 2026, so only Google models can answer with video.

Files are stored in <app home>/media/user-<id>/ and served by GET /chat/media/{file_name}; the chat
checkpoints only keep the file name. Files the user attaches (graph/attachments.py) are stored there too.
"""
import base64
import io
import re
import time
import uuid
import wave
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import httpx
from openai import OpenAI

from ez_llm_gateway.config import MEDIA_DIR

GOOGLE_API_HOST = "generativelanguage.googleapis.com"
GOOGLE_API_URL = f"https://{GOOGLE_API_HOST}/v1beta"
GOOGLE_API_REVISION = "2026-05-20"  # the response format parsed below (steps with content blocks)
GOOGLE_VOICE = "Kore"
OPENAI_VOICE = "alloy"

# Browsers give up on a request after about 5 minutes without an answer, so stay below that.
TIMEOUT_SECONDS = {"image": 180, "audio": 180, "video": 280}
FILE_POLL_SECONDS = 5

EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
    "audio/wav": "wav",
    "audio/mpeg": "mp3",
    "video/mp4": "mp4",
    "video/webm": "webm",
    "text/plain": "txt",  # only attached by users
}
# Images the providers accept as input.
IMAGE_INPUT_TYPES = ("image/png", "image/jpeg", "image/webp")
_MIME_ALIASES = {"audio/mp3": "audio/mpeg", "audio/x-wav": "audio/wav", "image/jpg": "image/jpeg"}
_FILE_NAME = re.compile(r"[0-9a-f]{32}\.(%s)" % "|".join(EXTENSIONS.values()))


class MediaError(RuntimeError):
    """The provider's answer has no usable media; the message is shown to the user."""


@dataclass
class Media:
    data: bytes
    mime_type: str
    text: str = ""  # anything the model said along with the media
    usage: dict | None = None  # like LangChain's usage_metadata


@dataclass
class InputFile:
    """An image or audio file to work from, e.g. the picture to modify."""

    name: str
    mime_type: str
    data: bytes


def needs_script(model_name: str) -> bool:
    """Text-to-speech models read their input aloud word for word, so they need the exact words."""
    return "tts" in model_name.lower()


def generate_media(
    kind: str, model_name: str, api_key: str, base_url: str, prompt: str, files: Sequence[InputFile] = ()
) -> Media:
    """Generate one image, audio clip or video ('kind') for the prompt, working from the files if any."""
    if httpx.URL(base_url).host == GOOGLE_API_HOST:
        return _google(kind, model_name, api_key, prompt, files)
    client = OpenAI(api_key=api_key, base_url=base_url, timeout=TIMEOUT_SECONDS[kind], max_retries=0)
    if kind == "image":
        return _openai_image(client, model_name, prompt, files)
    if kind == "audio":
        return _openai_audio(client, model_name, prompt, files)
    raise MediaError("The gateway can only generate video with Google models.")


# --- Google (Interactions API) -----------------------------------------------------

def _google(kind: str, model_name: str, api_key: str, prompt: str, files: Sequence[InputFile]) -> Media:
    deadline = time.monotonic() + TIMEOUT_SECONDS[kind]
    body: dict = {"model": model_name, "input": prompt, "response_format": {"type": kind}}
    if files:
        body["input"] = [
            {"type": "text", "text": prompt},
            *(
                {
                    "type": file.mime_type.split("/")[0],
                    "mime_type": file.mime_type,
                    "data": base64.b64encode(file.data).decode("ascii"),
                }
                for file in files
            ),
        ]
    if kind == "video":
        # Videos can be too large for an inline answer; Google must store the video for this.
        body["response_format"]["delivery"] = "uri"
    else:
        body["store"] = False
    if needs_script(model_name):
        body["generation_config"] = {"speech_config": [{"voice": GOOGLE_VOICE}]}

    headers = {"x-goog-api-key": api_key, "Api-Revision": GOOGLE_API_REVISION}
    with httpx.Client(headers=headers, timeout=TIMEOUT_SECONDS[kind], follow_redirects=True) as client:
        answer = _google_json(client.post(f"{GOOGLE_API_URL}/interactions", json=body))
        blocks = [
            block
            for step in answer.get("steps") or []
            if step.get("type") == "model_output"
            for block in step.get("content") or []
        ]
        text = "\n".join(block["text"] for block in blocks if block.get("type") == "text" and block.get("text"))
        media = next((block for block in reversed(blocks) if block.get("type") == kind), None)
        if media is None:
            reasons = [error.get("message") for error in answer.get("errors") or [] if error.get("message")]
            detail = " ".join(reasons) or text or f"status: {answer.get('status', 'unknown')}"
            raise MediaError(f"The model returned no {kind} ({detail})")
        if media.get("data"):
            data = base64.b64decode(media["data"])
        else:
            data = _google_file(client, media.get("uri") or "", deadline)

    usage = answer.get("usage")
    return Media(
        data=data,
        mime_type=media.get("mime_type") or ("video/mp4" if kind == "video" else ""),
        text=text,
        usage=usage
        and {
            "input_tokens": usage.get("total_input_tokens") or 0,
            "output_tokens": usage.get("total_output_tokens") or 0,
            "total_tokens": usage.get("total_tokens") or 0,
            "output_token_details": {"reasoning": usage.get("total_thought_tokens") or 0},
        },
    )


def _google_json(response: httpx.Response) -> dict:
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.is_error:
        error = body.get("error") if isinstance(body, dict) else None
        message = error.get("message") if isinstance(error, dict) else None
        raise MediaError(message or f"The provider answered with HTTP {response.status_code}.")
    return body


def _google_file(client: httpx.Client, uri: str, deadline: float) -> bytes:
    """Wait until a generated file is ready and download it."""
    match = re.search(r"files/([A-Za-z0-9_-]+)", uri)
    if match is None:
        raise MediaError("The model returned no file.")
    # Built from the id, not the returned address, so the API key only ever goes to Google.
    file_url = f"{GOOGLE_API_URL}/files/{match[1]}"
    while (state := _google_json(client.get(file_url)).get("state")) != "ACTIVE":
        if state == "FAILED":
            raise MediaError("The provider couldn't process the generated file.")
        if time.monotonic() + FILE_POLL_SECONDS > deadline:
            raise MediaError("The generated file wasn't ready in time.")
        time.sleep(FILE_POLL_SECONDS)
    download = client.get(f"{file_url}:download", params={"alt": "media"})
    if download.is_error:
        _google_json(download)
    return download.content


# --- OpenAI and compatible providers -------------------------------------------------

def _openai_image(client: OpenAI, model_name: str, prompt: str, files: Sequence[InputFile]) -> Media:
    if any(file.mime_type not in IMAGE_INPUT_TYPES for file in files):
        raise MediaError("This model can't make an image from an audio file.")
    if files:
        if client.base_url.host != "api.openai.com":  # e.g. xAI's edit endpoint isn't compatible
            raise MediaError("The gateway can only modify images with OpenAI and Google models.")
        result = client.images.edit(
            model=model_name,
            prompt=prompt,
            image=[
                (f"image-{number}.{EXTENSIONS[file.mime_type]}", file.data, file.mime_type)
                for number, file in enumerate(files, start=1)
            ],
        )
    else:
        result = client.images.generate(model=model_name, prompt=prompt)
    image = result.data[0] if result.data else None
    if image is not None and image.b64_json:
        data = base64.b64decode(image.b64_json)
    elif image is not None and image.url:
        data = httpx.get(image.url, timeout=60, follow_redirects=True).raise_for_status().content
    else:
        raise MediaError("The model returned no image.")
    usage = result.usage
    return Media(
        data=data,
        mime_type=image_type(data),
        usage=usage
        and {
            "input_tokens": usage.input_tokens or 0,
            "output_tokens": usage.output_tokens or 0,
            "total_tokens": usage.total_tokens or 0,
        },
    )


def _openai_audio(client: OpenAI, model_name: str, prompt: str, files: Sequence[InputFile]) -> Media:
    if needs_script(model_name):
        speech = client.audio.speech.create(
            model=model_name, voice=OPENAI_VOICE, input=prompt, response_format="mp3"
        )
        return Media(data=speech.content, mime_type="audio/mpeg")  # reports no token usage
    completion = client.chat.completions.create(
        model=model_name,
        modalities=["text", "audio"],
        audio={"voice": OPENAI_VOICE, "format": "wav"},
        messages=[
            {
                "role": "user",
                "content": [{"type": "text", "text": prompt}, *map(content_part, files)] if files else prompt,
            }
        ],
    )
    audio = completion.choices[0].message.audio if completion.choices else None
    if audio is None:
        raise MediaError("The model returned no audio.")
    usage = completion.usage
    return Media(
        data=base64.b64decode(audio.data),
        mime_type="audio/wav",
        text=audio.transcript or "",
        usage=usage
        and {
            "input_tokens": usage.prompt_tokens or 0,
            "output_tokens": usage.completion_tokens or 0,
            "total_tokens": usage.total_tokens or 0,
        },
    )


def content_part(file: InputFile) -> dict:
    """An image or audio file as a chat completions content part."""
    data = base64.b64encode(file.data).decode("ascii")
    if file.mime_type.startswith("image/"):
        return {"type": "image_url", "image_url": {"url": f"data:{file.mime_type};base64,{data}"}}
    audio_format = "wav" if file.mime_type == "audio/wav" else "mp3"
    return {"type": "input_audio", "input_audio": {"data": data, "format": audio_format}}


def image_type(data: bytes) -> str:
    if data.startswith(b"\x89PNG"):
        return "image/png"
    if data.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if data.startswith(b"GIF8"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


# --- Files -------------------------------------------------------------------------

def _pcm_to_wav(pcm: bytes, mime_type: str) -> bytes:
    """Raw 16-bit mono PCM (audio/l16, from older Gemini speech models) with the header players need."""
    rate = re.search(r"rate=(\d+)", mime_type)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(int(rate[1]) if rate else 24000)
        wav.writeframes(pcm)
    return buffer.getvalue()


def _user_dir(user_id: int) -> Path:
    return MEDIA_DIR / f"user-{int(user_id)}"


def save_media(user_id: int, media: Media) -> dict[str, str]:
    """Store the media for this user. Returns its file_name and mime_type."""
    data = media.data
    mime_type = media.mime_type.split(";")[0].strip().lower()
    if mime_type == "audio/l16":
        data, mime_type = _pcm_to_wav(data, media.mime_type), "audio/wav"
    mime_type = _MIME_ALIASES.get(mime_type, mime_type)
    if mime_type not in EXTENSIONS:
        raise MediaError(f"The model returned an unsupported file type ({mime_type or 'unknown'}).")
    return store_file(user_id, data, mime_type)


def store_file(user_id: int, data: bytes, mime_type: str) -> dict[str, str]:
    """Write a file of one of the types in EXTENSIONS to the user's folder, under a new name."""
    folder = _user_dir(user_id)
    folder.mkdir(parents=True, exist_ok=True)
    file_name = f"{uuid.uuid4().hex}.{EXTENSIONS[mime_type]}"
    (folder / file_name).write_bytes(data)
    return {"file_name": file_name, "mime_type": mime_type}


def find_media(user_id: int, file_name: str) -> tuple[Path, str] | None:
    """The path and MIME type of one of this user's files, or None."""
    if not _FILE_NAME.fullmatch(file_name):  # also keeps the path inside the user's folder
        return None
    path = _user_dir(user_id) / file_name
    if not path.is_file():
        return None
    return path, next(mime for mime, ext in EXTENSIONS.items() if path.suffix == f".{ext}")
