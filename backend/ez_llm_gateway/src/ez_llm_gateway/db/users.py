"""Database access for users, plus the dict of users by API key that requests are authorized with.

The dict is loaded once and created again after any committed change to a User row, so a new, activated or
deactivated user counts from the next request. It is per process: a change made outside the running backend
(e.g. by editing the database) counts only after a restart.
"""
import threading
from itertools import chain

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from ez_llm_gateway.db.database import SessionLocal
from ez_llm_gateway.db.models import Role, User

_CHANGED_FLAG = "users_changed"

_lock = threading.Lock()
_by_api_key: dict[str, User] | None = None
_generation = 0  # bumped on every change, so a load that raced a change isn't kept


def users_by_api_key() -> dict[str, User]:
    """Every user by API key. The users belong to no session: read them, but don't change them."""
    global _by_api_key
    with _lock:
        if _by_api_key is not None:
            return _by_api_key
        generation = _generation
    with SessionLocal() as session:
        users = {user.api_key: user for user in session.scalars(select(User))}
    with _lock:
        if generation == _generation:
            _by_api_key = users
    return users


def get_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == email))


def admin_exists(session: Session) -> bool:
    return session.scalar(select(User.id).where(User.role == Role.ADMIN).limit(1)) is not None


def active_admin_emails(session: Session) -> list[str]:
    return list(session.scalars(select(User.email).where(User.role == Role.ADMIN, User.is_active)))


def create_user(
    session: Session,
    *,
    email: str,
    hashed_password: str,
    api_key: str,
    role: Role = Role.USER,
    must_change_password: bool = False,
) -> User:
    user = User(
        email=email,
        hashed_password=hashed_password,
        api_key=api_key,
        role=role,
        is_active=True,
        must_change_password=must_change_password,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def set_password(session: Session, user: User, hashed_password: str) -> User:
    user.hashed_password = hashed_password
    user.must_change_password = False
    session.commit()
    session.refresh(user)
    return user


def set_active(session: Session, user: User, is_active: bool) -> User:
    user.is_active = is_active
    session.commit()
    session.refresh(user)
    return user


# --- Drop the dict on any committed change to a user ------------------------------

@event.listens_for(Session, "after_flush")
def _note_changes(session: Session, _flush_context) -> None:
    if any(isinstance(obj, User) for obj in chain(session.new, session.dirty, session.deleted)):
        session.info[_CHANGED_FLAG] = True


@event.listens_for(Session, "after_commit")
def _drop_after_commit(session: Session) -> None:
    global _by_api_key, _generation
    if session.info.pop(_CHANGED_FLAG, False):
        with _lock:
            _by_api_key = None
            _generation += 1


@event.listens_for(Session, "after_rollback")
def _forget_after_rollback(session: Session) -> None:
    session.info.pop(_CHANGED_FLAG, None)
