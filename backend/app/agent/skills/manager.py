"""按需读取已注册的 Skill 文件。"""
from pathlib import Path

from app.agent.skills.registry import SkillsRegistry
from app.exceptions import NotFoundError


class SkillManager:
    def __init__(self, skills_dir: Path, registry: SkillsRegistry):
        self.skills_dir = Path(skills_dir).resolve()
        self.registry = registry

    def load(self, name: str) -> str:
        if self.registry.get(name) is None:
            raise NotFoundError("Skill 未注册")
        path = self.skills_dir / name / "SKILL.md"
        if path.is_symlink() or path.parent.is_symlink() or not path.resolve().is_relative_to(self.skills_dir):
            raise ValueError("Skill 路径无效")
        with path.open("rb") as file:
            content = file.read(1024 * 1024 + 1)
        if len(content) > 1024 * 1024:
            raise ValueError("Skill 文件过大")
        return content.decode("utf-8")
