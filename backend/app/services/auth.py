"""Accounts: passwords, sign-in sessions and the per-user starter data.

- Passwords are hashed with scrypt (Python standard library) and a random salt per user.
- A session is a random token in an HttpOnly cookie; the database keeps only its SHA-256.
- Failed log-ins are rate limited per email address and per client address.
"""

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.config import get_config
from app.errors import AppError, conflict, invalid
from app.models import ApiToken, AuthAttempt, AuthSession, FinanceCategory, User

SESSION_COOKIE = "steady_session"
OWNER_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")  # placeholder owner from migration 0010
MIN_PASSWORD = 10
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")

STARTER_CATEGORIES = [
    ("expense", "Groceries"), ("expense", "Dining out"), ("expense", "Transport"), ("expense", "Housing & rent"),
    ("expense", "Bills & utilities"), ("expense", "Health"), ("expense", "Shopping"), ("expense", "Entertainment"),
    ("expense", "Education"), ("expense", "Other"),
    ("income", "Salary"), ("income", "Other income"),
]


# ---------------------------------------------------------------- passwords

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, maxmem=64 * 1024 * 1024, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        _, n, r, p, salt, digest = stored.split("$")
        expected = bytes.fromhex(digest)
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(expected), maxmem=64 * 1024 * 1024)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, expected)


_DUMMY_HASH = hash_password(secrets.token_hex(8))  # so unknown emails take as long as wrong passwords


def check_new_password(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise invalid("weak_password", f"Use at least {MIN_PASSWORD} characters for your password.")
    if len(password) > 200:
        raise invalid("weak_password", "That password is too long (200 characters at most).")


def normalize_email(email: str) -> str:
    e = email.strip().lower()
    if not _EMAIL.match(e) or len(e) > 254:
        raise invalid("email", "Enter a valid email address.")
    return e


# ---------------------------------------------------------------- recovery codes

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I, so it's easy to copy by hand


def new_recovery_code(user: User) -> str:
    """Make a fresh code (about 100 bits), store only its hash, and return it to show once."""
    raw = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(20))
    user.recovery_code_hash = hash_password(raw)
    return "-".join(raw[i:i + 5] for i in range(0, 20, 5))


def normalize_code(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch.isalnum())


def check_recovery_code(user: User | None, code: str) -> bool:
    if user is None or not user.recovery_code_hash:
        verify_password(normalize_code(code), _DUMMY_HASH)  # same time whether or not the account exists
        return False
    return verify_password(normalize_code(code), user.recovery_code_hash)


# ---------------------------------------------------------------- rate limiting

class AttemptLimiter:
    """At most ``limit`` attempts per key in ``window`` seconds.

    Stored in the database (not memory) so the limit holds when several server instances run,
    as on serverless hosts. Each recorded attempt is committed at once, so it counts even when
    the request then fails.
    """

    def __init__(self, scope: str, limit: int, window: int) -> None:
        self.scope, self.limit, self.window = scope, limit, window

    def check(self, db: Session, *keys: str) -> None:
        since = func.now() - timedelta(seconds=self.window)
        for k in keys:
            oldest, count = db.execute(
                select(func.min(AuthAttempt.created_at), func.count())
                .where(AuthAttempt.key == f"{self.scope}:{k}", AuthAttempt.created_at > since)).one()
            if count >= self.limit:
                age = db.scalar(select(func.extract("epoch", func.now() - oldest)))
                wait = int((self.window - float(age)) // 60) + 1
                raise AppError(429, "too_many_attempts", f"Too many attempts. Try again in about {wait} minutes.")

    def fail(self, db: Session, *keys: str) -> None:
        for k in keys:
            db.add(AuthAttempt(key=f"{self.scope}:{k}"))
        # Old attempts are no longer needed: keep the table small.
        db.execute(delete(AuthAttempt).where(AuthAttempt.created_at < func.now() - timedelta(days=1)))
        db.commit()


login_limiter = AttemptLimiter("login", limit=8, window=15 * 60)
signup_limiter = AttemptLimiter("signup", limit=get_config().signup_limit_per_hour, window=60 * 60)
reset_limiter = AttemptLimiter("reset", limit=5, window=15 * 60)


# ---------------------------------------------------------------- sessions

def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def act_as(db: Session, user_id: uuid.UUID) -> None:
    """From now on this session works as ``user_id`` (this transaction and later ones)."""
    db.info["user_id"] = user_id
    db.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": str(user_id)})


def create_session(db: Session, user: User, now: datetime, days: int) -> str:
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(user_id=user.id, token_hash=_token_hash(token), expires_at=now + timedelta(days=days),
                       last_seen_at=now))
    user.last_login_at = now
    return token


def user_for_token(db: Session, token: str, now: datetime) -> uuid.UUID | None:
    s = db.scalars(select(AuthSession).where(AuthSession.token_hash == _token_hash(token))).first()
    if s is None:
        return None
    if s.expires_at <= now:
        db.delete(s)
        db.commit()
        return None
    if now - s.last_seen_at > timedelta(hours=1):  # don't write on every request
        s.last_seen_at = now
        db.commit()
    return s.user_id


def end_session(db: Session, token: str) -> None:
    s = db.scalars(select(AuthSession).where(AuthSession.token_hash == _token_hash(token))).first()
    if s is not None:
        db.delete(s)


def end_other_sessions(db: Session, user_id: uuid.UUID, keep_token: str | None) -> None:
    keep = _token_hash(keep_token) if keep_token else None
    for s in db.scalars(select(AuthSession).where(AuthSession.user_id == user_id)):
        if s.token_hash != keep:
            db.delete(s)


# ---------------------------------------------------------------- widget keys

WIDGET_KEY_PREFIX = "stdy_"


def create_api_token(db: Session, user_id: uuid.UUID, name: str) -> tuple[ApiToken, str]:
    """A new read-only widget key. The key itself is returned once and never stored."""
    raw = WIDGET_KEY_PREFIX + secrets.token_urlsafe(32)
    t = ApiToken(user_id=user_id, name=name.strip() or "Widget", prefix=raw[:12], token_hash=_token_hash(raw),
                 scope="widget:read")
    db.add(t)
    db.flush()
    return t, raw


def user_for_api_token(db: Session, raw: str, now: datetime) -> uuid.UUID | None:
    if not raw.startswith(WIDGET_KEY_PREFIX):
        return None
    t = db.scalars(select(ApiToken).where(ApiToken.token_hash == _token_hash(raw))).first()
    if t is None:
        return None
    if t.last_used_at is None or now - t.last_used_at > timedelta(hours=1):  # don't write on every refresh
        t.last_used_at = now
        db.commit()
    return t.user_id


# ---------------------------------------------------------------- accounts

def seed_new_user(db: Session) -> None:
    """Per-user starter data (the session must already act as the new user)."""
    for i, (kind, name) in enumerate(STARTER_CATEGORIES):
        db.add(FinanceCategory(name=name, kind=kind, sort_order=i))


def normalize_name(name: str) -> str:
    n = " ".join(name.split())
    if not n:
        raise invalid("name", "Enter your name.")
    if len(n) > 80:
        raise invalid("name", "That name is too long (80 characters at most).")
    return n


def sign_up(db: Session, name: str, email: str, password: str, claim_existing: bool) -> User:
    """Create the account. It does not sign in: the person logs in afterwards."""
    name = normalize_name(name)
    email = normalize_email(email)
    check_new_password(password)
    if db.scalars(select(User).where(User.email == email)).first():
        raise conflict("email_taken", "An account with that email already exists. Log in instead.")
    if claim_existing:
        owner = db.get(User, OWNER_ID)
        if owner is not None and owner.email is None:  # data from before accounts existed: it becomes yours
            owner.name, owner.email, owner.password_hash = name, email, hash_password(password)
            db.flush()
            act_as(db, owner.id)
            return owner
    user = User(name=name, email=email, password_hash=hash_password(password))
    db.add(user)
    db.flush()
    act_as(db, user.id)
    seed_new_user(db)
    db.flush()
    return user


def log_in(db: Session, email: str, password: str) -> User | None:
    try:
        email = normalize_email(email)
    except AppError:
        return None
    user = db.scalars(select(User).where(User.email == email)).first()
    if user is None:
        verify_password(password, _DUMMY_HASH)
        return None
    return user if verify_password(password, user.password_hash) else None
