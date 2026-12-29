from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.user import User, UserPhoto, UserSession


class UserRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, user_id: str) -> User | None:
        return self.db.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        return self.db.execute(
            select(User).where(func.lower(User.email) == email.lower())
        ).scalar_one_or_none()

    def list_all(self) -> list[User]:
        return list(self.db.execute(select(User).order_by(User.sort_order, User.created_at)).scalars())

    def next_sort_order(self) -> int:
        return int(self.db.execute(select(func.coalesce(func.max(User.sort_order), 0))).scalar_one()) + 1

    def add(self, user: User) -> User:
        self.db.add(user)
        self.db.commit()
        return user

    def save(self) -> None:
        self.db.commit()

    # --- photos ---------------------------------------------------------------

    def get_photo(self, user_id: str) -> UserPhoto | None:
        return self.db.get(UserPhoto, user_id)

    def photo_stamps(self) -> dict[str, datetime]:
        """user id -> when their photo last changed (no image bytes loaded)."""
        rows = self.db.execute(select(UserPhoto.user_id, UserPhoto.updated_at))
        return {uid: at for uid, at in rows}

    def save_photo(self, user_id: str, content_type: str, data: bytes, now: datetime) -> None:
        photo = self.get_photo(user_id)
        if photo is None:
            self.db.add(UserPhoto(user_id=user_id, content_type=content_type, data=data, updated_at=now))
        else:
            photo.content_type, photo.data, photo.updated_at = content_type, data, now
        self.db.commit()

    def delete_photo(self, user_id: str) -> None:
        self.db.execute(delete(UserPhoto).where(UserPhoto.user_id == user_id))
        self.db.commit()

    # --- sessions -------------------------------------------------------------

    def add_session(self, token_hash: str, user_id: str, now: datetime) -> None:
        self.db.add(UserSession(token_hash=token_hash, user_id=user_id, created_at=now, last_seen_at=now))
        self.db.commit()

    def get_session(self, token_hash: str) -> UserSession | None:
        return self.db.get(UserSession, token_hash)

    def delete_session(self, token_hash: str) -> None:
        self.db.execute(delete(UserSession).where(UserSession.token_hash == token_hash))
        self.db.commit()

    def delete_sessions_for(self, user_id: str, keep: str | None = None) -> None:
        stmt = delete(UserSession).where(UserSession.user_id == user_id)
        if keep:
            stmt = stmt.where(UserSession.token_hash != keep)
        self.db.execute(stmt)
        self.db.commit()
