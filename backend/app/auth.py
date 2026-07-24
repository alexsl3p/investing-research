"""Single-user auth (MVP): password from env, signed session cookie.
API access alternatively via Bearer token (API_TOKEN env)."""
import hmac

from fastapi import Depends, HTTPException, Request
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import User, UserPreferences

COOKIE_NAME = "session"
SESSION_MAX_AGE = 60 * 60 * 24 * 14  # 14 days

_serializer = URLSafeTimedSerializer(settings.secret_key, salt="session")


def make_session_token(user_id: str) -> str:
    return _serializer.dumps({"uid": user_id})


def read_session_token(token: str) -> str | None:
    try:
        data = _serializer.loads(token, max_age=SESSION_MAX_AGE)
        return data.get("uid")
    except BadSignature:
        return None


def check_password(password: str) -> bool:
    return hmac.compare_digest(password, settings.app_password)


def ensure_default_user(db: Session) -> User:
    user = db.scalar(select(User).where(User.email == settings.app_user_email))
    if user is None:
        user = User(email=settings.app_user_email)
        db.add(user)
        db.flush()
        db.add(UserPreferences(user_id=user.id, mode=settings.mode,
                               monthly_cost_limit_usd=settings.monthly_cost_limit_usd))
        db.commit()
    return user


def _user_from_request(request: Request, db: Session) -> User | None:
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer ") and settings.api_token:
        if hmac.compare_digest(auth.removeprefix("Bearer "), settings.api_token):
            return ensure_default_user(db)
    token = request.cookies.get(COOKIE_NAME)
    if token:
        uid = read_session_token(token)
        if uid:
            user = db.get(User, uid)
            if user:
                return user
    return None


def require_user(request: Request, db: Session = Depends(get_db)) -> User:
    user = _user_from_request(request, db)
    if user is None:
        raise HTTPException(status_code=401, detail="Не авторизован")
    return user


def optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    return _user_from_request(request, db)
