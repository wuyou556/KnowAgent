"""注册按需读取 Skill 的工具。"""

from app.agent.skills.tools import SkillArgs
from app.agent.skills.manager import SkillManager
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolPermission
from app.tools.schemas import ToolSpec


def register_skill_tools(registry: ToolRegistry, manager: SkillManager) -> None:
    def load_skill(args: SkillArgs) -> str:
        return manager.load(args.name)

    registry.register(ToolSpec(
        name="load_skill",
        description="按名称读取适合当前任务的 Skill 指引。",
        args_schema=SkillArgs,
        executor=load_skill,
        permission=ToolPermission.READ,
        requires_context=False,
        timeout=5,
        retryable=False,
        display_name="加载 Skill",
    ))
