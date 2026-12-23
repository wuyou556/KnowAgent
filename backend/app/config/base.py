"""应用、鉴权、数据库和文件存储配置。"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigBase(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=True, extra="ignore")


class AppSettings(ConfigBase):
    APP_NAME: str = "LearnAgent"
    DEBUG: bool = True


class AuthSettings(ConfigBase):
    AUTH_ALLOWED_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    AUTH_COOKIE_SECURE: bool = False
    AUTH_TRUSTED_PROXY_IPS: str = ""


class DatabaseSettings(ConfigBase):
    DATABASE_URL: str = "postgresql+psycopg://knowagent:knowagent123@localhost:5432/knowagent"
    SQL_ECHO: bool = False


class StorageSettings(ConfigBase):
    UPLOAD_DIR: str = str(Path(__file__).resolve().parent.parent / "uploads")


@lru_cache()
def get_app_settings() -> AppSettings:
    return AppSettings()


@lru_cache()
def get_auth_settings() -> AuthSettings:
    return AuthSettings()


@lru_cache()
def get_database_settings() -> DatabaseSettings:
    return DatabaseSettings()


@lru_cache()
def get_storage_settings() -> StorageSettings:
    return StorageSettings()
