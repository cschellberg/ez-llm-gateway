"""Authorization endpoints: login, register, change password, activate/deactivate users."""
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from ez_llm_gateway.auth import (
    EMAIL_PATTERN,
    authenticate,
    delete_temporary_password_file,
    generate_api_key,
    get_user_pending_password_change,
    hash_password,
    require_admin,
    verify_password,
)
from ez_llm_gateway.db import get_session
from ez_llm_gateway.db.models import Role, User
from ez_llm_gateway.db.users import create_user, get_user_by_email, set_active, set_password
from ez_llm_gateway.mail import MailError, mail_configured, send_email

logger = logging.getLogger(__name__)

MIN_PASSWORD_LENGTH = 8

router = APIRouter(prefix="/auth", tags=["authorization"])


# --- Schemas ------------------------------------------------------------------

class EmailField(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not EMAIL_PATTERN.fullmatch(value):
            raise ValueError("Not a valid email address")
        return value


class LoginRequest(EmailField):
    password: str


class LoginResponse(BaseModel):
    email: str
    role: Role
    api_key: str
    password_change_required: bool


class RegisterRequest(EmailField):
    password: str = Field(min_length=MIN_PASSWORD_LENGTH)


class RegisterResponse(BaseModel):
    email: str
    role: Role
    api_key: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH)


class UserStatusRequest(EmailField):
    pass


class UserStatusResponse(BaseModel):
    email: str
    is_active: bool


# --- Endpoints ----------------------------------------------------------------

@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest, session: Session = Depends(get_session)) -> LoginResponse:
    user = authenticate(session, body.email, body.password)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is deactivated")
    return LoginResponse(
        email=user.email,
        role=user.role,
        api_key=user.api_key,
        password_change_required=user.must_change_password,
    )


def _email_api_key(email: str, api_key: str) -> None:
    """Runs after the response; the user already has the key from it, so a failure is only logged."""
    try:
        send_email(
            email,
            "Your EZ LLM Gateway API key",
            "Welcome to EZ LLM Gateway.\n\n"
            f"Your API key: {api_key}\n\n"
            "Send it in the header of each request:\n"
            f"Authorization: Bearer {api_key}\n\n"
            "Keep it secret: anyone who has it can use the gateway as you.\n",
        )
    except MailError as exc:
        logger.warning("The API key of a new user was not emailed: %s", exc)


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
def register(
    body: RegisterRequest, background_tasks: BackgroundTasks, session: Session = Depends(get_session)
) -> RegisterResponse:
    """Create a user and, if email is set up, email them their API key."""
    if get_user_by_email(session, body.email) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered")
    user = create_user(
        session,
        email=body.email,
        hashed_password=hash_password(body.password),
        api_key=generate_api_key(),
        role=Role.USER,
    )
    if mail_configured():
        background_tasks.add_task(_email_api_key, user.email, user.api_key)
    return RegisterResponse(email=user.email, role=user.role, api_key=user.api_key)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: ChangePasswordRequest,
    user: User = Depends(get_user_pending_password_change),
    session: Session = Depends(get_session),
) -> None:
    user = session.get(User, user.id)  # the authorized user comes from memory; this one can be changed
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
    if not verify_password(body.old_password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Old password is incorrect")
    if body.new_password == body.old_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="New password must differ from the old one")
    set_password(session, user, hash_password(body.new_password))
    delete_temporary_password_file(user.email)


def _set_user_active(email: str, is_active: bool, admin: User, session: Session) -> UserStatusResponse:
    user = get_user_by_email(session, email)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.id == admin.id and not is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot deactivate yourself")
    user = set_active(session, user, is_active)
    return UserStatusResponse(email=user.email, is_active=user.is_active)


@router.post("/users/activate", response_model=UserStatusResponse)
def activate_user(
    body: UserStatusRequest,
    admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
) -> UserStatusResponse:
    return _set_user_active(body.email, True, admin, session)


@router.post("/users/deactivate", response_model=UserStatusResponse)
def deactivate_user(
    body: UserStatusRequest,
    admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
) -> UserStatusResponse:
    return _set_user_active(body.email, False, admin, session)
