"""Skill 会话状态辅助函数。"""
from typing import TypedDict


class SkillState(TypedDict):
    loaded_skills: dict[str, str]
    active_skills: list[str]


def get_skill_state(state: dict) -> SkillState:
    loaded = state.get("loaded_skills")
    return {
        "loaded_skills": dict(loaded) if isinstance(loaded, dict) else {},
        "active_skills": list(state.get("active_skills") or []),
    }
