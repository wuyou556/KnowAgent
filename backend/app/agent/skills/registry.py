

from pathlib import Path


class SkillsRegistry:
    def __init__(self):
        self.skills: dict[str, dict] = {}

    def registry(self, name: str, description: str):
        self.skills[name] = {
            "name": name,
            "description": description,
        }

    def get(self, name: str):
        return self.skills.get(name)

    def names(self) -> list[str]:
            return sorted(self.skills)
        