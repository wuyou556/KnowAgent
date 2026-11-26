"""Skill 加载和激活状态转换。"""
from app.agent.skills.manager import SkillManager
from app.agent.skills.state import get_skill_state


def load_skill(name: str, state: dict, manager: SkillManager) -> dict:
    skills = get_skill_state(state)
    if manager.registry.get(name) is None:
        raise ValueError("Skill 未注册")
    if name not in skills["loaded_skills"]:
        skills["loaded_skills"][name] = manager.load(name)
    if name not in skills["active_skills"]:
        skills["active_skills"].append(name)
    return skills


def deactivate_skill(name: str, state: dict) -> dict:
    skills = get_skill_state(state)
    if name not in skills["active_skills"]:
        raise ValueError("Skill 当前未激活")
    skills["active_skills"].remove(name)
    return skills
