"""Database access for users."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ez_llm_gateway.db.models import Role, User


def get_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == email))


def get_user_by_api_key(session: Session, api_key: str) -> User | None:
    return session.scalar(select(User).where(User.api_key == api_key))


def admin_exists(session: Session) -> bool:
    return session.scalar(select(User.id).where(User.role == Role.ADMIN).limit(1)) is not None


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
