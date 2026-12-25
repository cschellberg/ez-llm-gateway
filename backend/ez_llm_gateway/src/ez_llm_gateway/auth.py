"""Password hashing, API keys, request authorization and admin bootstrap."""
import os
import re
import secrets
from pathlib import Path

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from ez_llm_gateway.config import EMAIL_DIR
from ez_llm_gateway.db import SessionLocal, get_session
from ez_llm_gateway.db.models import Role, User
from ez_llm_gateway.db.users import admin_exists, create_user, get_user_by_api_key, get_user_by_email

API_KEY_PREFIX = "ezlg_"
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

_password_hash = PasswordHash.recommended()
# Verified against when the email is unknown, so login takes the same time either way.
_DUMMY_HASH = _password_hash.hash("dummy-password")

_bearer = HTTPBearer(auto_error=False, description="The API key returned by POST /auth/login or /auth/register.")


# --- Passwords and keys -------------------------------------------------------

def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return _password_hash.verify(password, hashed_password)


def generate_api_key() -> str:
    return API_KEY_PREFIX + secrets.token_urlsafe(32)


def generate_temporary_password() -> str:
    return secrets.token_urlsafe(12)


def authenticate(session: Session, email: str, password: str) -> User | None:
    """Return the user if the email/password pair is correct, else None."""
    user = get_user_by_email(session, email)
    if user is None:
        verify_password(password, _DUMMY_HASH)
        return None
    return user if verify_password(password, user.hashed_password) else None


# --- Temporary password file (admin only, until email sending exists) ---------

def temporary_password_file(email: str) -> Path:
    return EMAIL_DIR / f"{email}.txt"


def _write_temporary_password(email: str, password: str) -> Path:
    EMAIL_DIR.mkdir(parents=True, exist_ok=True)
    path = temporary_password_file(email)
    path.write_text(password + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def delete_temporary_password_file(email: str) -> None:
    temporary_password_file(email).unlink(missing_ok=True)


# --- Admin bootstrap ----------------------------------------------------------

def create_admin_user(email: str) -> Path | None:
    """Create the admin user with a temporary password, on first install only.

    The temporary password is stored hashed in the database and in plain text in
    email/<email>.txt. Returns that file's path, or None if an admin already exists.
    """
    email = email.strip().lower()
    if not EMAIL_PATTERN.fullmatch(email):
        raise ValueError(f"Not a valid email address: {email!r}")
    with SessionLocal() as session:
        if admin_exists(session):
            return None
        if get_user_by_email(session, email) is not None:
            raise ValueError(f"A non-admin user with email {email} already exists")
        temporary_password = generate_temporary_password()
        create_user(
            session,
            email=email,
            hashed_password=hash_password(temporary_password),
            api_key=generate_api_key(),
            role=Role.ADMIN,
            must_change_password=True,
        )
    return _write_temporary_password(email, temporary_password)


# --- FastAPI dependencies -----------------------------------------------------

def _user_from_bearer(
    credentials: HTTPAuthorizationCredentials | None, session: Session
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing API key. Send 'Authorization: Bearer <api_key>'.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = get_user_by_api_key(session, credentials.credentials)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is deactivated")
    return user


def get_user_pending_password_change(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    session: Session = Depends(get_session),
) -> User:
    """Authenticated user, even if they still have to change a temporary password."""
    return _user_from_bearer(credentials, session)


def get_current_user(user: User = Depends(get_user_pending_password_change)) -> User:
    """Authenticated user who has no pending password change."""
    if user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Password change required. Call POST /auth/change-password first.",
        )
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != Role.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return user
