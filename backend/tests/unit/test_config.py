"""验证按业务拆分后的配置读取和隔离。"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config.agent import AgentSettings, CheckpointSettings
from app.config.base import AppSettings, DatabaseSettings, StorageSettings, get_app_settings, get_auth_settings
from app.config.document_import import DocumentImportSettings, MinerUSettings
from app.config.models import ChatModelSettings, VLMSettings
from app.config.langsmith import load_langsmith_environment


def test_langsmith_environment_loads_only_tracing_settings(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LANGSMITH_TRACING=true\nLANGSMITH_PROJECT=文件项目\nAPP_NAME=不应加载\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("LANGSMITH_TRACING", raising=False)
    monkeypatch.setenv("LANGSMITH_PROJECT", "进程项目")
    monkeypatch.delenv("APP_NAME", raising=False)

    load_langsmith_environment(env_file)

    import os
    assert os.environ["LANGSMITH_TRACING"] == "true"
    assert os.environ["LANGSMITH_PROJECT"] == "进程项目"
    assert "APP_NAME" not in os.environ


def test_business_settings_read_the_same_env_file(tmp_path, monkeypatch):
    values = {
        "APP_NAME": "测试应用",
        "MINERU_TIMEOUT_SECONDS": "12",
        "DOCUMENT_IMPORT_MAX_PDF_PAGES": "8",
        "DEEPSEEK_API_KEY": "main-key",
        "VLM_API_KEY": "backup-key",
        "AGENT_CONTEXT_KEEP_RECENT_TURNS": "5",
        "AGENT_CONTEXT_OFFLOAD_THRESHOLD_CHARS": "9600",
    }
    for key in values:
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("\n".join(f"{key}={value}" for key, value in values.items()), encoding="utf-8")

    assert AppSettings(_env_file=env_file).APP_NAME == "测试应用"
    assert MinerUSettings(_env_file=env_file).MINERU_TIMEOUT_SECONDS == 12
    assert DocumentImportSettings(_env_file=env_file).DOCUMENT_IMPORT_MAX_PDF_PAGES == 8
    assert ChatModelSettings(_env_file=env_file).DEEPSEEK_API_KEY == "main-key"
    assert VLMSettings(_env_file=env_file).VLM_API_KEY.get_secret_value() == "backup-key"
    agent = AgentSettings(_env_file=env_file)
    assert agent.AGENT_CONTEXT_KEEP_RECENT_TURNS == 5
    assert agent.AGENT_CONTEXT_OFFLOAD_THRESHOLD_CHARS == 9600


def test_sql_logging_is_independent_and_disabled_by_default():
    assert AppSettings(_env_file=None).DEBUG is True
    assert DatabaseSettings(_env_file=None).SQL_ECHO is False
    assert DatabaseSettings(_env_file=None, SQL_ECHO=True).SQL_ECHO is True


def test_compaction_target_must_be_below_trigger():
    with pytest.raises(ValidationError, match="压缩目标比例"):
        AgentSettings(_env_file=None, AGENT_CONTEXT_COMPACT_TRIGGER_RATIO=0.6, AGENT_CONTEXT_COMPACT_TARGET_RATIO=0.7)


def test_invalid_unrelated_configuration_does_not_block_other_business(tmp_path, monkeypatch):
    monkeypatch.delenv("MINERU_TIMEOUT_SECONDS", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("MINERU_TIMEOUT_SECONDS=-1\n", encoding="utf-8")

    assert AppSettings(_env_file=env_file).APP_NAME
    with pytest.raises(ValidationError):
        MinerUSettings(_env_file=env_file)


def test_settings_caches_are_independent(monkeypatch):
    get_app_settings.cache_clear()
    get_auth_settings.cache_clear()
    try:
        monkeypatch.setenv("APP_NAME", "第一次")
        first = get_app_settings()
        auth = get_auth_settings()
        monkeypatch.setenv("APP_NAME", "第二次")
        assert get_app_settings() is first
        get_app_settings.cache_clear()
        assert get_app_settings().APP_NAME == "第二次"
        assert get_auth_settings() is auth
    finally:
        get_app_settings.cache_clear()
        get_auth_settings.cache_clear()


def test_checkpoint_uri_validation():
    assert CheckpointSettings(_env_file=None, AGENT_CHECKPOINT_DATABASE_URL=" postgres://localhost/db ").AGENT_CHECKPOINT_DATABASE_URL == "postgres://localhost/db"
    with pytest.raises(ValidationError):
        CheckpointSettings(_env_file=None, AGENT_CHECKPOINT_DATABASE_URL="postgresql+psycopg://localhost/db")


def test_default_storage_and_skill_paths(monkeypatch):
    monkeypatch.delenv("UPLOAD_DIR", raising=False)
    monkeypatch.delenv("SKILLS_DIR", raising=False)
    backend = Path(__file__).resolve().parents[2]
    assert Path(StorageSettings(_env_file=None).UPLOAD_DIR) == backend / "app" / "uploads"
    assert Path(AgentSettings(_env_file=None).SKILLS_DIR) == backend / "skills"
