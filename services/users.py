"""Sign-in and user management rules (client request, Nov 2026; spec 01 minus 2-factor).

- Sign in with email + password, or name + password while a person has no email yet.
- A person with no stored password signs in with DEFAULT_USER_PASSWORD (.env); Settings reminds
  them to set their own (must_change_password). Passwords: Argon2id, at least 8 characters.
- 5 wrong passwords lock the account for 15 minutes. Sessions end after 30 minutes idle or 12 hours.
- Chair and secretary (ADMINS) add board members, edit anyone's name/email, reset passwords and
  disable/enable anyone but themselves. Everyone else changes only their own email and password.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone  # not datetime.UTC: the server runs Python 3.10

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.models.user import User
from app.repositories.user_repository import UserRepository

ADMINS = ("chair", "sec")
MIN_PASSWORD = 8
MAX_ATTEMPTS = 5
LOCK_FOR = timedelta(minutes=15)
IDLE_LIMIT = timedelta(minutes=30)
ABSOLUTE_LIMIT = timedelta(hours=12)
_TOUCH_EVERY = timedelta(minutes=1)  # don't write last_seen_at on every request

WRONG = "The email or password is not right. Check them and try again."
LOCKED = "Too many attempts. Try again in 15 minutes or ask the secretary."
DISABLED = "This account has been turned off. Ask the board secretary."
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_hasher = PasswordHasher()  # argon2-cffi's default is Argon2id


class UserError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        self.message = message


def now() -> datetime:
    return datetime.now(timezone.utc)  # noqa: UP017


def default_password() -> str:
    value = os.environ.get("DEFAULT_USER_PASSWORD", "")
    if not value:
        raise UserError(503, "Sign-in is not set up yet: DEFAULT_USER_PASSWORD is missing on the server.")
    return value


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def password_matches(user: User, password: str) -> bool:
    if user.password_hash is None:
        return hmac.compare_digest(password.encode(), default_password().encode())
    try:
        return _hasher.verify(user.password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def check_password_rules(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise UserError(400, f"The password needs at least {MIN_PASSWORD} characters.")


def clean_email(email: str) -> str:
    email = email.strip().lower()
    if not _EMAIL_RE.match(email):
        raise UserError(400, "That doesn't look like an email address. Check it and try again.")
    return email


# --- sign-in --------------------------------------------------------------------


def sign_in(repo: UserRepository, password: str, email: str | None, user_id: str | None) -> User:
    user = repo.get_by_email(email.strip()) if email else None
    if user is None and user_id and not email:
        user = repo.get(user_id)
        if user is not None and user.email:
            user = None  # once a person has an email, they sign in with it
    if user is None:
        raise UserError(401, WRONG)
    t = now()
    if user.locked_until and user.locked_until > t:
        raise UserError(423, LOCKED)
    if not password_matches(user, password):
        user.failed_attempts += 1
        if user.failed_attempts >= MAX_ATTEMPTS:
            user.failed_attempts, user.locked_until = 0, t + LOCK_FOR
            repo.save()
            raise UserError(423, LOCKED)
        repo.save()
        raise UserError(401, WRONG)
    if not user.active:
        raise UserError(403, DISABLED)
    user.failed_attempts, user.locked_until = 0, None
    repo.save()
    return user


def start_session(repo: UserRepository, user: User) -> str:
    token = new_token()
    repo.add_session(hash_token(token), user.id, now())
    return token


def session_user(repo: UserRepository, token: str | None) -> User | None:
    """The signed-in user for a cookie, or None (expired sessions are removed)."""
    if not token:
        return None
    key = hash_token(token)
    session = repo.get_session(key)
    if session is None:
        return None
    t = now()
    if t - session.last_seen_at > IDLE_LIMIT or t - session.created_at > ABSOLUTE_LIMIT:
        repo.delete_session(key)
        return None
    user = repo.get(session.user_id)
    if user is None or not user.active:
        repo.delete_session(key)
        return None
    if t - session.last_seen_at > _TOUCH_EVERY:
        session.last_seen_at = t
        repo.save()
    return user


# --- own profile ------------------------------------------------------------------


def change_own_password(repo: UserRepository, user: User, current: str, new: str, token: str | None) -> None:
    if not password_matches(user, current):
        raise UserError(400, "Your current password is not right.")
    check_password_rules(new)
    if hmac.compare_digest(new.encode(), current.encode()):
        raise UserError(400, "Choose a new password that is different from the current one.")
    user.password_hash = hash_password(new)
    user.must_change_password = False
    repo.save()
    repo.delete_sessions_for(user.id, keep=hash_token(token) if token else None)  # sign out elsewhere


def change_own_email(repo: UserRepository, user: User, email: str, current_password: str) -> None:
    if not password_matches(user, current_password):
        raise UserError(400, "Your current password is not right.")
    set_email(repo, user, email)


def set_email(repo: UserRepository, user: User, email: str | None) -> None:
    value = clean_email(email) if email and email.strip() else None
    if value:
        other = repo.get_by_email(value)
        if other is not None and other.id != user.id:
            raise UserError(409, "Another person already uses that email address.")
    user.email = value
    repo.save()


# --- admin --------------------------------------------------------------------------


def require_admin(actor_id: str) -> None:
    if actor_id not in ADMINS:
        raise UserError(403, "Only the board chair or secretary can manage users.")


def new_board_member(repo: UserRepository, name: str, email: str, password: str) -> User:
    name = name.strip()
    if not name:
        raise UserError(400, "Enter the person's name.")
    email = clean_email(email)
    if repo.get_by_email(email) is not None:
        raise UserError(409, "Another person already uses that email address.")
    check_password_rules(password)
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:20] or "member"
    user_id, n = f"bm-{slug}", 2
    while repo.get(user_id) is not None:
        user_id, n = f"bm-{slug}-{n}", n + 1
    return repo.add(
        User(
            id=user_id,
            name=name,
            role="Board member",
            votes=True,
            email=email,
            password_hash=hash_password(password),
            must_change_password=True,
            active=True,
            failed_attempts=0,
            sort_order=repo.next_sort_order(),
        )
    )


def rename(repo: UserRepository, user: User, name: str) -> None:
    name = name.strip()
    if not name:
        raise UserError(400, "Enter the person's name.")
    user.name = name
    repo.save()


def reset_password(repo: UserRepository, user: User, password: str) -> None:
    check_password_rules(password)
    user.password_hash = hash_password(password)
    user.must_change_password = True
    user.failed_attempts, user.locked_until = 0, None
    repo.save()
    repo.delete_sessions_for(user.id)


def set_active(repo: UserRepository, actor_id: str, user: User, active: bool) -> None:
    if user.id == actor_id and not active:
        raise UserError(400, "You can't turn off your own account.")
    user.active = active
    repo.save()
    if not active:
        repo.delete_sessions_for(user.id)


# --- profiles and photos -------------------------------------------------------------

PROFILE_FIELDS = ("phone", "company", "committees", "about")
MAX_PHOTO_BYTES = 5 * 1024 * 1024
_PHOTO_TYPES = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"))


def require_self_or_admin(actor_id: str, user_id: str) -> None:
    if actor_id != user_id and actor_id not in ADMINS:
        raise UserError(403, "You can only change your own profile.")


def set_profile(repo: UserRepository, user: User, changes: dict[str, object]) -> None:
    """Only keys present in `changes` are touched; "" clears a text field."""
    for field in PROFILE_FIELDS:
        if field in changes:
            value = changes[field]
            setattr(user, field, (value.strip() or None) if isinstance(value, str) else None)
    if "joined_board" in changes:
        user.joined_board = changes["joined_board"]  # type: ignore[assignment]
    repo.save()


def check_photo(data: bytes) -> str:
    """Returns the content type. Judged by the file's first bytes, never its name."""
    if not data:
        raise UserError(400, "The photo is empty. Choose a JPG or PNG picture.")
    if len(data) > MAX_PHOTO_BYTES:
        raise UserError(413, "The photo is bigger than 5 MB. Choose a smaller picture.")
    for magic, content_type in _PHOTO_TYPES:
        if data.startswith(magic):
            return content_type
    raise UserError(400, "That file is not a JPG or PNG picture. Choose a JPG or PNG photo.")


def set_photo(repo: UserRepository, user: User, data: bytes) -> None:
    repo.save_photo(user.id, check_photo(data), data, now())
