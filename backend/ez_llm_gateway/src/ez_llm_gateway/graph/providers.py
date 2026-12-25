"""Which OpenAI-compatible endpoint serves a gateway model.

gateway_models stores only the model name and its API key, so the provider is inferred from the
model name. Every endpoint below accepts the OpenAI chat completions API, so one client
(LangChain's ChatOpenAI) works for all of them.
"""
import re

# (pattern on the lower-cased model name, base URL), checked in order.
PROVIDER_BASE_URLS: list[tuple[str, str]] = [
    (r"^(gpt-|o\d|chatgpt|dall-e|tts-|whisper)", "https://api.openai.com/v1"),
    (r"^claude", "https://api.anthropic.com/v1/"),
    (r"^(gemini|gemma|imagen)", "https://generativelanguage.googleapis.com/v1beta/openai/"),
    (r"^(mistral|open-mistral|ministral|codestral|pixtral|magistral|devstral)", "https://api.mistral.ai/v1"),
    (r"^deepseek", "https://api.deepseek.com/v1"),
    (r"^grok", "https://api.x.ai/v1"),
    (r"^command", "https://api.cohere.ai/compatibility/v1"),
    (r"^sonar", "https://api.perplexity.ai"),
    (r"^(qwen|qwq)", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"),
]


def provider_base_url(model_name: str) -> str | None:
    name = model_name.lower()
    for pattern, base_url in PROVIDER_BASE_URLS:
        if re.match(pattern, name):
            return base_url
    return None
