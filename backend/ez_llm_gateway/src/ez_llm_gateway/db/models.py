"""ORM models."""
import enum

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Double, Enum, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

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
    INACTIVE = "inactive"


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

    # Deleting a model also deletes its token consumption rows (done by the ORM; SQLite doesn't
    # enforce foreign keys by default, ondelete=CASCADE covers PostgreSQL/MySQL).
    token_consumption: Mapped[list["GatewayTokenConsumption"]] = relationship(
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

    # Removing a model from the gateway also removes its metrics. The ORM does the delete (SQLite
    # doesn't enforce foreign keys by default); ondelete=CASCADE covers PostgreSQL/MySQL too.
    metrics: Mapped["GatewayModelMetrics | None"] = relationship(
        back_populates="gateway_model", cascade="all, delete-orphan"
    )


class GatewayModelMetrics(Base):
    """Invocation counts for one gateway model, updated by the chat state graph."""

    __tablename__ = "gateway_model_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    gateway_model_id: Mapped[int] = mapped_column(
        ForeignKey("gateway_models.id", ondelete="CASCADE"), unique=True, index=True
    )
    successful_invocations: Mapped[int] = mapped_column(Integer, default=0)
    failed_invocations: Mapped[int] = mapped_column(Integer, default=0)

    gateway_model: Mapped[GatewayModel] = relationship(back_populates="metrics")
    # Errors of failed invocations, oldest first; removed together with the metrics row.
    errors: Mapped[list["GatewayError"]] = relationship(
        back_populates="metrics", cascade="all, delete-orphan", order_by="GatewayError.id"
    )


class GatewayError(Base):
    """The error message of one failed invocation, shortened to at most 2 sentences."""

    __tablename__ = "gateway_errors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    gateway_model_metrics_id: Mapped[int] = mapped_column(
        ForeignKey("gateway_model_metrics.id", ondelete="CASCADE"), index=True
    )
    error_message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    metrics: Mapped[GatewayModelMetrics] = relationship(back_populates="errors")


class GatewayTokenConsumption(Base):
    """Tokens used by one answer of the chat state graph, one row per successful model invocation."""

    __tablename__ = "gateway_token_consumption"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    llm_model_id: Mapped[int] = mapped_column(ForeignKey("llm_models.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # As reported by the provider; None if it didn't report them.
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # output_tokens excludes the reasoning tokens, whatever the provider's convention (see
    # graph/state_graph.token_counts). Rows from before text_reasoning_output_tokens existed have None there.
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text_reasoning_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)

    llm_model: Mapped[LLMModel] = relationship(back_populates="token_consumption")
