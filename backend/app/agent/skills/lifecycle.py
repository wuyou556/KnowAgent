from app.agent.state import AgentState
from app.agent.skills.manager import SkillManager
from app.agent.skills.registry import SkillsRegistry
from app.agent.skills.state import get_skill_state


def load_skill(
    name: str,
    state: AgentState,
    registry: SkillsRegistry,
    manager: SkillManager,
) -> dict:
    if registry.get(name) is None:
        raise ValueError(f"当前加载 skill 未注册：{name}")

    # 加载进缓存，无需直接读取
    manager.load(name)

    skill_state = get_skill_state(state)
    loaded_skills, active_skills = skill_state["loaded_skills"], skill_state["active_skills"]

    loaded_skills = list(loaded_skills)
    active_skills = list(active_skills)

    if name not in loaded_skills:
        loaded_skills.append(name)
    if name not in active_skills:
        active_skills.append(name)

    return {
        "loaded_skills": loaded_skills,
        "active_skills": active_skills,
    }
    