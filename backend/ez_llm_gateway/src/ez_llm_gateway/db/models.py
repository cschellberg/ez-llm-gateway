"""ORM models."""
import enum

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Double, Enum, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from ez_llm_gateway.config import get_settings
from ez_llm_gateway.db.database import Base


class Role(str, enum.Enum):
    ADMIN = "admin"
    USER = "user"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    api_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    role: Mapped[Role] = mapped_column(
        Enum(Role, values_callable=lambda roles: [r.value for r in roles], name="user_role"),
        default=Role.USER,
    )
    # True while the user still has a temporary password that must be changed.
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)


class ModelType(str, enum.Enum):
    TEXT = "text"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"


# What a model can be given: a prompt, and the kinds of file that can be attached to a query.
INPUT_TYPES = (ModelType.TEXT, ModelType.IMAGE, ModelType.AUDIO)


class ModelStatus(str, enum.Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"  # deprecated or retired
    PAUSED = "paused"  # temporarily off; the gateway treats it like INACTIVE


class LLMProvider(Base):
    """A company whose models are in llm_models, maintained by the admin."""

    __tablename__ = "llm_providers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider_name: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    # Base URL of the provider's OpenAI-compatible API, where its models are called. Empty only for a
    # provider that an import added without knowing it.
    external_url: Mapped[str] = mapped_column(String(2048), default="")
    # The key the provider's models are called with; empty if there is none. Stored as given (it must be
    # sent to the provider) and never returned by the API.
    api_key: Mapped[str] = mapped_column(Text, default="")

    @property
    def has_api_key(self) -> bool:
        return bool(self.api_key)


class LLMModel(Base):
    """A commonly used online model, initially imported from init_files/llm_models.json, then maintained by the admin."""

    __tablename__ = "llm_models"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_name: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    model_description: Mapped[str] = mapped_column(Text)
    provider_id: Mapped[int] = mapped_column(ForeignKey("llm_providers.id"), index=True)
    # Prices in USD per 1 million tokens, 0 by default; None if unknown or the model isn't priced per
    # token (evaluates_none: an explicit None is stored as NULL instead of becoming the default).
    input_cost: Mapped[float | None] = mapped_column(
        Double().evaluates_none(), nullable=True, default=0.0, server_default="0"
    )
    output_cost: Mapped[float | None] = mapped_column(
        Double().evaluates_none(), nullable=True, default=0.0, server_default="0"
    )
    # Price of the reasoning ("thinking") tokens, which output_cost doesn't cover.
    text_reason_output_cost: Mapped[float] = mapped_column(Double, default=0.0, server_default="0")
    # USD per hour; the hourly check alerts the admin when the model's calls cost more (report_scheduler.py).
    hourly_cost_limit: Mapped[float] = mapped_column(
        Double, default=lambda: get_settings().default_hourly_cost_limit, server_default="1"
    )

    # Deleting a model also deletes its gateway_response rows (done by the ORM; SQLite doesn't
    # enforce foreign keys by default, ondelete=CASCADE covers PostgreSQL/MySQL).
    responses: Mapped[list["GatewayResponse"]] = relationship(
        back_populates="llm_model", cascade="all, delete-orphan"
    )
    # Every output type the model can produce (ModelType values, at least one), e.g. ["text", "image"].
    # Assign a new list to change it: in-place changes to a JSON column aren't tracked.
    model_types: Mapped[list[str]] = mapped_column(JSON)
    # The kinds of input the model can read (INPUT_TYPES), always including text. Assign a new list here too.
    input_types: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["text"])
    status: Mapped[ModelStatus] = mapped_column(
        Enum(ModelStatus, values_callable=lambda statuses: [s.value for s in statuses], name="llm_model_status"),
        default=ModelStatus.ACTIVE,
    )

    provider: Mapped[LLMProvider] = relationship(lazy="joined")

    @property
    def provider_name(self) -> str:
        return self.provider.provider_name

    @property
    def external_url(self) -> str:
        return self.provider.external_url

    @validates("model_types")
    def _normalize_model_types(self, _key: str, types: list[str]) -> list[str]:
        """Known types only, without duplicates, in the order of ModelType."""
        chosen = {ModelType(t) for t in types}
        if not chosen:
            raise ValueError("A model needs at least one type")
        return [t.value for t in ModelType if t in chosen]

    @validates("input_types")
    def _normalize_input_types(self, _key: str, types: list[str]) -> list[str]:
        """Without duplicates, in the order of INPUT_TYPES; text is always there (every model gets a prompt)."""
        chosen = {ModelType(t) for t in types} | {ModelType.TEXT}
        if not chosen <= set(INPUT_TYPES):
            raise ValueError("Input types can be text, image and audio")
        return [t.value for t in INPUT_TYPES if t in chosen]


class GatewayModel(Base):
    """A model from llm_models that the admin has made available through the gateway."""

    __tablename__ = "gateway_models"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    llm_model_id: Mapped[int] = mapped_column(ForeignKey("llm_models.id"), unique=True, index=True)

    llm_model: Mapped[LLMModel] = relationship(lazy="joined")


class GatewayResponse(Base):
    """The outcome of one model invocation by the chat state graph: an answer or an error."""

    __tablename__ = "gateway_response"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    llm_model_id: Mapped[int] = mapped_column(ForeignKey("llm_models.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    successful: Mapped[bool] = mapped_column(Boolean)
    # Why the request failed, shortened to at most 2 sentences; None if it succeeded or gave no message.
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # As reported by the provider; None if it didn't report them or the request failed.
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # output_tokens excludes the reasoning tokens, whatever the provider's convention (see
    # graph/state_graph.token_counts).
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text_reasoning_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)

    llm_model: Mapped[LLMModel] = relationship(back_populates="responses")
