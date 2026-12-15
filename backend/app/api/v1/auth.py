"""用户认证、登录会话和请求限流。"""
from datetime import datetime, timedelta, timezone
import hashlib
import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config.base import get_app_settings, get_auth_settings
from app.core.auth import hash_password, hash_session_token, new_session_token, verify_password
from app.database import SessionLocal, get_db
from app.models.auth import AuthRateLimit, LoginSession, User

router = APIRouter(prefix="/auth", tags=["认证"])
COOKIE_NAME = "knowagent_session"
DUMMY_HASH = hash_password("不可用于登录的占位密码")


class LoginCredentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str
    password: str

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9_]{3,32}", value, flags=re.ASCII):
            raise ValueError("用户名应为 3 至 32 位字母、数字或下划线")
        return value


class Credentials(LoginCredentials):
    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if not 15 <= len(value) <= 128:
            raise ValueError("密码长度应为 15 至 128 个字符")
        return value


class UserResponse(BaseModel):
    id: UUID
    username: str


def _rate_limit(request: Request, kind: str, username: str = "") -> None:
    # 不信任客户端提供的转发头；代理地址的解释由 ASGI 服务器受信代理配置负责。
    ip = request.client.host if request.client else "unknown"
    keys = [(f"{kind}:ip:{ip}", 5 if kind == "register" else 30)]
    if kind == "login":
        keys.append((f"login:user:{ip}:{username}", 8))
    hashed_keys = sorted((hashlib.sha256(key.encode()).hexdigest(), limit) for key, limit in keys)
    with SessionLocal() as db:
        # 同一限流键跨进程串行化，避免并发请求绕过滚动窗口。
        for key, _ in hashed_keys:
            lock_key = int.from_bytes(bytes.fromhex(key[:16]), "big", signed=True)
            db.execute(select(func.pg_advisory_xact_lock(lock_key)))
        now = db.scalar(select(func.clock_timestamp()))
        cutoff = now - timedelta(minutes=15)
        retry_after = 0
        for key, limit in hashed_keys:
            stmt = insert(AuthRateLimit).values(key=key, window_start=now, count=1)
            stmt = stmt.on_conflict_do_update(
                index_elements=[AuthRateLimit.key, AuthRateLimit.window_start],
                set_={"count": AuthRateLimit.count + 1},
            )
            db.execute(stmt)
            rows = db.execute(select(AuthRateLimit.window_start, AuthRateLimit.count).where(
                AuthRateLimit.key == key, AuthRateLimit.window_start > cutoff,
            ).order_by(AuthRateLimit.window_start)).all()
            excess = sum(row.count for row in rows) - limit
            for row in rows:
                if excess <= 0:
                    break
                excess -= row.count
                retry_after = max(retry_after, int((row.window_start + timedelta(minutes=15) - now).total_seconds()) + 1)
        db.commit()
    if retry_after:
        raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试", headers={"Retry-After": str(retry_after)})


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    if not token or len(token) > 256:
        raise HTTPException(status_code=401, detail="请先登录")
    now = datetime.now(timezone.utc)
    user = db.execute(
        select(User).join(LoginSession, LoginSession.user_id == User.id).where(
            LoginSession.token_hash == hash_session_token(token),
            LoginSession.revoked_at.is_(None), LoginSession.expires_at > now,
            User.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录")
    return user


def _revoke_current(db: Session, request: Request) -> None:
    token = request.cookies.get(COOKIE_NAME)
    if token and len(token) <= 256:
        db.execute(update(LoginSession).where(
            LoginSession.token_hash == hash_session_token(token), LoginSession.revoked_at.is_(None),
        ).values(revoked_at=datetime.now(timezone.utc)))


def _issue_session(db: Session, request: Request, response: Response, user: User) -> UserResponse:
    _revoke_current(db, request)
    token = new_session_token()
    db.add(LoginSession(user_id=user.id, token_hash=hash_session_token(token),
                        expires_at=datetime.now(timezone.utc) + timedelta(days=7)))
    db.commit()
    response.set_cookie(COOKIE_NAME, token, max_age=7 * 86400, httponly=True,
                        secure=get_auth_settings().AUTH_COOKIE_SECURE or not get_app_settings().DEBUG,
                        samesite="lax", path="/")
    return UserResponse(id=user.id, username=user.username)


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    _rate_limit(request, "register", body.username)
    user = User(username=body.username, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.flush()
        return _issue_session(db, request, response, user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="用户名已存在") from None


@router.post("/login", response_model=UserResponse)
def login(body: LoginCredentials, request: Request, response: Response, db: Session = Depends(get_db)):
    _rate_limit(request, "login", body.username)
    user = db.execute(select(User).where(User.username == body.username)).scalar_one_or_none()
    valid = verify_password(user.password_hash if user else DUMMY_HASH, body.password[:128])
    valid = valid and len(body.password) <= 128
    if not user or not user.is_active or not valid:
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    return _issue_session(db, request, response, user)


@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)):
    return UserResponse(id=user.id, username=user.username)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    _revoke_current(db, request)
    db.commit()
    response.delete_cookie(COOKIE_NAME, path="/", secure=get_auth_settings().AUTH_COOKIE_SECURE or not get_app_settings().DEBUG,
                           httponly=True, samesite="lax")
