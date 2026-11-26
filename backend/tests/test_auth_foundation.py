"""认证基础功能测试。"""
from app.core.auth import hash_password, hash_session_token, new_session_token, verify_password
from app.models.auth import LoginSession, User


def test_password_hash_is_salted_and_validated():
    first = hash_password("正确的示例密码")
    second = hash_password("正确的示例密码")
    assert first != second
    assert "正确的示例密码" not in first
    assert verify_password(first, "正确的示例密码")
    assert not verify_password(first, "错误密码")
    assert not verify_password("无效哈希", "错误密码")


def test_session_tokens_are_random_and_stored_as_hashes():
    first, second = new_session_token(), new_session_token()
    assert first != second
    assert hash_session_token(first) == hash_session_token(first)
    assert hash_session_token(first) != hash_session_token(second)
    assert len(hash_session_token(first)) == 64


def test_auth_model_schema():
    assert User.__table__.c.username.unique
    assert LoginSession.__table__.c.token_hash.unique
    assert not LoginSession.__table__.c.user_id.nullable
    assert next(iter(LoginSession.__table__.c.user_id.foreign_keys)).ondelete == "CASCADE"
