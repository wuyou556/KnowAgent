from pathlib import Path


class SkillManager:
    def __init__(self, skills_dir: Path, max_cache_size: int = 32):
        self.skills_dir = skills_dir
        self.max_cache_size = max_cache_size
        self.cache: dict[str, str] = {}

    def get_skill_path(self, name: str) -> Path:
        return Path(self.skills_dir / name / "skill.md")

    def load(self, name: str) -> str:
        if name not in self.cache:
            path = self.get_skill_path(name)
            content = path.read_text(encoding="utf-8")
            self.cache[name] = content
        return self.cache[name]

    def get(self, name: str) -> str | None:
        return self.cache.get(name)