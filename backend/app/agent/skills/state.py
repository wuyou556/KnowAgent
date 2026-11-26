from typing import TypedDict


class SkillState(TypedDict):
    loaded_skills: list[str]
    active_skills: list[str]

def get_skill_state(state: dict) -> SkillState:
    return {
        "loaded_skills": state.get("loaded_skills") or [],
        "active_skills": state.get("active_skills") or [],
    }