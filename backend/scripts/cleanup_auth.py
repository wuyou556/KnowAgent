"""清理已过期的认证会话和限流记录。"""
from datetime import datetime, timedelta, timezone
from sqlalchemy import delete, or_
from app.database import SessionLocal
from app.models.auth import AuthRateLimit, LoginSession


def main():
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        sessions = db.execute(delete(LoginSession).where(or_(LoginSession.expires_at < now, LoginSession.revoked_at.is_not(None))))
        limits = db.execute(delete(AuthRateLimit).where(AuthRateLimit.window_start < now - timedelta(minutes=15)))
        db.commit()
        print(f"已清理 {sessions.rowcount} 个会话和 {limits.rowcount} 条限流记录")


if __name__ == "__main__":
    main()
