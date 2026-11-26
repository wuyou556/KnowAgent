"""系统 Skill 元数据发现。"""
from pathlib import Path
import re
import yaml

_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


class SkillsRegistry:
    def __init__(self):
        self.skills: dict[str, dict] = {}

    def registry(self, name: str, description: str):
        if not _NAME.fullmatch(name) or not description.strip() or name in self.skills:
            raise ValueError("Skill 名称或描述无效，或名称重复")
        self.skills[name] = {"name": name, "description": description.strip()}

    def get(self, name: str):
        return self.skills.get(name)

    def names(self) -> list[str]:
        return sorted(self.skills)

    @classmethod
    def discover(cls, root: Path):
        registry = cls()
        if not root.exists():
            return registry
        for path in sorted(root.iterdir()):
            if not path.is_dir() or path.is_symlink():
                continue
            entry = path / "SKILL.md"
            if not entry.is_file() or entry.is_symlink():
                continue
            with entry.open(encoding="utf-8") as file:
                if file.readline().strip() != "---":
                    raise ValueError(f"Skill 元数据缺失：{path.name}")
                lines = []
                for line in file:
                    if line.strip() == "---":
                        break
                    lines.append(line)
                    if sum(map(len, lines)) > 16384:
                        raise ValueError(f"Skill 元数据过大：{path.name}")
                else:
                    raise ValueError(f"Skill 元数据未结束：{path.name}")
            metadata = yaml.safe_load("".join(lines))
            if not isinstance(metadata, dict) or metadata.get("name") != path.name or not isinstance(metadata.get("description"), str):
                raise ValueError(f"Skill 元数据无效：{path.name}")
            registry.registry(path.name, metadata["description"])
        return registry
