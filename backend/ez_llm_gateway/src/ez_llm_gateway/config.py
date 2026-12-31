"""Application settings, loaded from env/.env (excluded from git).

The application home (the folder holding env/ and db/) is:
  1. the folder named by the EZ_LLM_GATEWAY_HOME environment variable, if set;
  2. otherwise the nearest folder, starting at the current working directory and
     moving up through its parents, that contains env/.env;
  3. otherwise the current working directory.
"""
import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _find_app_home() -> Path:
    configured = os.environ.get("EZ_LLM_GATEWAY_HOME")
    if configured:
        return Path(configured).resolve()
    cwd = Path.cwd().resolve()
    for folder in (cwd, *cwd.parents):
        if (folder / "env" / ".env").is_file():
            return folder
    return cwd


APP_HOME = _find_app_home()
ENV_FILE = APP_HOME / "env" / ".env"
# Holds <email>.txt files with the admin's temporary password when it can't be emailed.
EMAIL_DIR = APP_HOME / "email"
DEFAULT_SQLITE_PATH = APP_HOME / "db" / "ez_llm_gateway.db"
# Images, audio and video generated in chats, one folder per user.
MEDIA_DIR = APP_HOME / "media"
# JSON exports of the llm_models table, one timestamped file per export.
MODEL_EXPORTS_DIR = APP_HOME / "model_exports"

# Gemini's OpenAI-compatible endpoint; any OpenAI-compatible endpoint works.
GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
DEFAULT_LLM_MODEL = "gemini-3-flash-preview"  # has a free tier in the Gemini API
DEFAULT_MAIL_URL = "smtp://smtp.gmail.com:587"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")

    app_name: str = "EZ LLM Gateway"
    host: str = "127.0.0.1"
    port: int = Field(default=8080, ge=1, le=65535)
    database_url: str = f"sqlite:///{DEFAULT_SQLITE_PATH.as_posix()}"
    database_echo: bool = False

    # LLM the chat uses to classify queries and write speech scripts (via an OpenAI-compatible endpoint)
    llm_model: str = DEFAULT_LLM_MODEL
    llm_api_key: str | None = None
    llm_base_url: str = GEMINI_OPENAI_BASE_URL

    # Mail server for outgoing email (mail.py). For Gmail the key is an app password, not the account's password.
    mail_url: str = DEFAULT_MAIL_URL
    mail_api_key: str | None = None
    mail_from: str | None = None  # the sender's address, also the user name unless mail_url has one

    # Failed invocations of one gateway model allowed per hour; with more, the admin gets an email.
    max_model_invocation_failure: int = Field(default=4, ge=0)
    # hourly_cost_limit (USD) of models added without one; with a higher cost in an hour, the admin gets an email.
    default_hourly_cost_limit: float = Field(default=1.0, ge=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
