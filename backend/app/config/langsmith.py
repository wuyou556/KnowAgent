"""将本地追踪配置提供给 LangSmith SDK。"""

import os
from pathlib import Path

from dotenv import dotenv_values


def load_langsmith_environment(env_file: str | Path = ".env") -> None:
    """只加载 LangSmith 变量，已有进程环境变量优先。"""
    for name, value in dotenv_values(env_file, encoding="utf-8").items():
        if name.startswith("LANGSMITH_") and value is not None:
            os.environ.setdefault(name, value)
