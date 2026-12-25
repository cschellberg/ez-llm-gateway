"""ORM models."""
import enum

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Double, Enum, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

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
    OTHER = "other"


class ModelStatus(str, enum.Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"


class LLMModel(Base):
    """A commonly used online model, initially filled by the LLM data job (cron/), then maintained by the admin."""

    __tablename__ = "llm_models"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_name: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    model_description: Mapped[str] = mapped_column(Text)
    model_url: Mapped[str] = mapped_column(String(2048))
    # Prices in USD per 1 million tokens; None if unknown or the model isn't priced per token.
    input_cost: Mapped[float | None] = mapped_column(Double, nullable=True)
    output_cost: Mapped[float | None] = mapped_column(Double, nullable=True)

    # Deleting a model also deletes its token consumption rows (done by the ORM; SQLite doesn't
    # enforce foreign keys by default, ondelete=CASCADE covers PostgreSQL/MySQL).
    token_consumption: Mapped[list["GatewayTokenConsumption"]] = relationship(
        back_populates="llm_model", cascade="all, delete-orphan"
    )
    model_type: Mapped[ModelType] = mapped_column(
        Enum(ModelType, values_callable=lambda types: [t.value for t in types], name="llm_model_type")
    )
    status: Mapped[ModelStatus] = mapped_column(
        Enum(ModelStatus, values_callable=lambda statuses: [s.value for s in statuses], name="llm_model_status"),
        default=ModelStatus.ACTIVE,
    )


class GatewayModel(Base):
    """A model from llm_models that the admin has made available through the gateway."""

    __tablename__ = "gateway_models"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    llm_model_id: Mapped[int] = mapped_column(ForeignKey("llm_models.id"), unique=True, index=True)
    # The provider API key used to call this model. Stored as given (it must be sent to the provider).
    model_api_key: Mapped[str] = mapped_column(Text)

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
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)

    llm_model: Mapped[LLMModel] = relationship(back_populates="token_consumption")
