"""What the gateway works out from a model's name: a provider for models that come without one, and which
files the model can read.

Models are called at their provider's external_url (llm_providers), the base URL of an API that accepts
OpenAI chat completions, so one client (LangChain's ChatOpenAI) works for all of them.
"""
import re
from urllib.parse import urlsplit

# (pattern on the lower-cased model name, provider name, base URL of its API), checked in order.
_KNOWN_PROVIDERS = [
    (r"^(gpt-|o\d|chatgpt|dall-e|tts-|whisper)", "OpenAI", "https://api.openai.com/v1"),
    (r"^claude", "Anthropic", "https://api.anthropic.com/v1/"),
    (r"^(gemini|gemma|imagen)", "Google", "https://generativelanguage.googleapis.com/v1beta/openai/"),
    (
        r"^(mistral|open-mistral|ministral|codestral|pixtral|magistral|devstral)",
        "Mistral AI",
        "https://api.mistral.ai/v1",
    ),
    (r"^grok", "xAI", "https://api.x.ai/v1"),
    (r"^deepseek", "DeepSeek", "https://api.deepseek.com/v1"),
    (r"^command", "Cohere", "https://api.cohere.ai/compatibility/v1"),
    (r"^sonar", "Perplexity", "https://api.perplexity.ai"),
    (r"^(qwen|qwq)", "Alibaba Cloud", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"),
]


def infer_provider(model_name: str, model_url: str) -> tuple[str, str]:
    """The provider's name and API base URL for a model from before llm_providers existed.

    For an unknown provider the name is the host of the model's old URL and the base URL is empty: the
    admin has to enter it.
    """
    for pattern, name, base_url in _KNOWN_PROVIDERS:
        if re.match(pattern, model_name.lower()):
            return name, base_url
    return (urlsplit(model_url.strip()).hostname or "Unknown").removeprefix("www."), ""


# Which models can read an attached image or audio file (pattern on the lower-cased model name). The
# llm_models table only says what a model produces. Used when the gateway chooses a model, and to leave
# earlier files out for models that would reject them; a model the user picks is always tried.
READS_IMAGES = re.compile(
    r"gpt-(?!3|4$|4-\d{4}|audio)|chatgpt|o[134](?!-mini|-preview)|o4-mini|claude|gemini(?!.*tts)"
    r"|pixtral|mistral-(small|medium|large)|ministral|grok-(?!beta|[23](?!.*vision)|imagin)|command-.*vision|qwen.*vl"
)
READS_AUDIO = re.compile(r"gemini(?!.*(tts|image))|gpt-(4o-)?(mini-)?audio")


def can_read(model_name: str, kind: str) -> bool:
    """Whether the model accepts files of this kind ('text', 'image' or 'audio'). Text goes in the prompt."""
    if kind == "text":
        return True
    pattern = READS_IMAGES if kind == "image" else READS_AUDIO
    return pattern.match(model_name.lower()) is not None
