import asyncio
import json
from typing import Literal
from pathlib import Path
from pydantic import ValidationError

from langchain_core.messages import ToolCall, ToolMessage, AIMessage, SystemMessage
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.config import get_stream_writer
from langgraph.runtime import Runtime
from app.agent.context import AgentContext

from app.agent.state import AgentState
from app.agent.prompts import build_system_prompt
from app.config import get_settings
from app.tools.executor import ToolExecutor
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolPermission, ToolSpec
from app.agent.skills.registry import SkillsRegistry
from app.agent.skills.manager import SkillManager
from app.agent.skills.lifecycle import load_skill, deactivate_skill
from app.agent.skills.state import get_skill_state
from app.agent.skills.tools import SkillArgs

# 只打在主 Agent 的 LLM 上，service 层据此过滤流式 token，
# 避免子图 / 工具内部的 LLM 输出混进回答
MAIN_AGENT_TAG = "main-agent"

def build_graph(
    llm,
    registry: ToolRegistry | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    skill_manager: SkillManager | None = None,
):

    settings = get_settings()
    if skill_manager is None:
        skill_registry = SkillsRegistry.discover(Path(settings.SKILLS_DIR))
        skill_manager = SkillManager(Path(settings.SKILLS_DIR), Path(settings.SKILLS_SNAPSHOT_DIR), skill_registry)
    original_registry = registry or ToolRegistry()
    registry = ToolRegistry()
    for name in original_registry.names():
        registry.register(original_registry.get(name))
    skill_tools_enabled = bool(skill_manager.registry.names()) or skill_manager.skills_dir.exists()
    if skill_tools_enabled:
        for name, description in (("activate_skill", "加载并激活一个适合当前任务的 Skill；已加载的版本会继续使用。"),
                                  ("deactivate_skill", "当前任务不再需要某个 Skill 时将其停用，已加载版本仍保留。")):
            registry.register(ToolSpec(name=name, description=description, args_schema=SkillArgs, executor=lambda args: None))
    tools = registry.to_openai_tools()
    executor = ToolExecutor(registry)

    if tools:
        llm = llm.bind_tools(tools)
    llm = llm.with_config(tags=[MAIN_AGENT_TAG])

    #  -- 节点 --
    def load_context(state: AgentState):
        # 每个用户轮次入口清空临时字段；工具循环不会经过此节点
        return {
            "tool_call_count": 0,
            "pending_tool_calls": [],
            "rejected_tool_messages": [],
            "final_response": "",
            "error_info": "",
        }

    def prepare_messages(state: AgentState):
        return {"system_prompt": build_system_prompt()}

    async def agent(state: AgentState, runtime: Runtime[AgentContext]):
        # system prompt 只在调用时临时拼接，不写进 messages：
        messages = state["messages"]
        system_prompt = state.get("system_prompt") or build_system_prompt()
        names = skill_manager.registry.names()
        if runtime.context is not None and runtime.context.attachment_object_key:
            system_prompt += (
                "\n\n当前消息附带一个 Markdown 文件。若用户要求解析、整理或导入该文件，"
                "先调用 list_knowledge_outline 获取当前知识库结构，再调用 prepare_knowledge_draft；"
                "草稿会通过界面卡片展示，不能把草稿正文写入回答。"
            )
        if names:
            catalog = "\n".join(f"- {name}: {skill_manager.registry.get(name)['description']}" for name in names)
            system_prompt += "\n\n可用 Skill（需要时调用 activate_skill，任务切换时调用 deactivate_skill）：\n" + catalog
        skills = get_skill_state(state)
        if skills["active_skills"] and not names:
            system_prompt += "\n\n任务切换时可调用 deactivate_skill 停用不再需要的 Skill。"
        for name in skills["active_skills"]:
            digest = skills["loaded_skills"].get(name)
            if digest is None:
                raise ValueError("激活的 Skill 缺少版本标识")
            system_prompt += f"\n\n当前激活的 Skill：{name}\n" + skill_manager.get(digest)
        messages = [SystemMessage(system_prompt), *messages]
        response = await llm.ainvoke(messages)
        return {"messages": [response]}

    def validate_tool_calls(state: AgentState) -> dict:
        tool_calls = state["messages"][-1].tool_calls
        tool_call_count = state["tool_call_count"]
        max_tool_call_count = settings.AGENT_MAX_TOOL_CALLS

        allowed: list[ToolCall] = []
        rejected_messages: list[ToolMessage] = []

        for tc in tool_calls:
            spec = registry.get(tc["name"])
            # 检查工具是否存在
            if spec is None:
                available = ", ".join(registry.names()) or "(无)"
                rejected_messages.append(
                    ToolMessage(
                        content=f"工具 {tc['name']} 不存在。可用工具：{available}",
                        tool_call_id=tc["id"],
                        name=tc["name"],
                        status="error",
                    )
                )
                continue
            # 工具执行数达上限
            if tool_call_count + len(allowed) >= max_tool_call_count:
                rejected_messages.append(
                    ToolMessage(
                        content=(
                            f"工具调用次数已达上限（{max_tool_call_count} 次）。"
                            "请根据已有信息直接回答，不要再调用工具。若信息不足以支撑回答，请不要编造答案，请向用户说明。"
                        ),
                        tool_call_id=tc["id"],
                        name=tc["name"],
                        status="error",
                    )
                )
                continue
            # 权限检查
            if spec.permission not in (ToolPermission.READ, ToolPermission.TASK):
                rejected_messages.append(
                    ToolMessage(
                        content=(
                            f"工具 {tc['name']} 需要用户确认（权限：{spec.permission.value}），"
                            "当前阶段不支持写操作，请勿调用。"
                        ),
                        tool_call_id=tc["id"],
                        name=tc["name"],
                        status="error",
                    )
                )
                continue
            # 放行
            allowed.append(tc)

        return {
            "pending_tool_calls": allowed,
            "tool_call_count": tool_call_count + len(allowed),
            "rejected_tool_messages": rejected_messages,
        }

    async def run_tools(state: AgentState, runtime: Runtime[AgentContext]) -> dict:
        pending = state.get("pending_tool_calls", [])
        rejected = state.get("rejected_tool_messages", [])
        writer = get_stream_writer()

        async def run_one(tc: ToolCall) -> ToolMessage:
            spec = registry.get(tc["name"])
            display = spec.display_name if spec and spec.display_name else tc["name"]

            writer({"type": "tool_started", "tool": display, "call_id": tc["id"]})
            result = await executor.execute(tc["name"], tc["args"], runtime.context)
            writer({"type": "tool_completed", "tool": display, "call_id": tc["id"], "ok": result.ok})

            if result.ok:
                if tc["name"] == "prepare_knowledge_draft":
                    try:
                        payload = json.loads(result.content)
                        writer({
                            "type": "draft_ready",
                            "draft_markdown": str(payload["draft_markdown"]),
                            "revision": int(payload.get("revision", 1)),
                            "status": str(payload.get("status", "awaiting_review")),
                        })
                    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                        return ToolMessage(
                            content="文档草稿生成失败，请稍后重试。",
                            tool_call_id=tc["id"],
                            name=tc["name"],
                            status="error",
                        )
                    return ToolMessage(
                        content="文档已整理为待确认草稿，草稿正文已展示在界面卡片中。等待用户检查和确认。",
                        tool_call_id=tc["id"],
                        name=tc["name"],
                    )
                return ToolMessage(
                    content=result.content,
                    tool_call_id=tc["id"],
                    name=tc["name"],
                )
            return ToolMessage(
                content=f"工具执行失败：{result.error}",
                tool_call_id=tc["id"],
                name=tc["name"],
                status="error",
            )

        skills = get_skill_state(state)
        special = {"activate_skill", "deactivate_skill"}
        ordinary = [tc for tc in pending if tc["name"] not in special or not skill_tools_enabled]
        ordinary_results = iter(await asyncio.gather(*[run_one(tc) for tc in ordinary]))
        executed = []
        for tc in pending:
            if tc not in ordinary:
                writer({"type": "tool_started", "tool": tc["name"], "call_id": tc["id"]})
                try:
                    if runtime.context is None:
                        raise ValueError("缺少可信会话上下文")
                    name = SkillArgs.model_validate(tc["args"]).name
                    skills = load_skill(name, skills, skill_manager) if tc["name"] == "activate_skill" else deactivate_skill(name, skills)
                    message, ok = "Skill 状态已更新。", True
                except (ValueError, OSError, ValidationError):
                    message, ok = "Skill 操作失败，请检查名称及状态。", False
                writer({"type": "tool_completed", "tool": tc["name"], "call_id": tc["id"], "ok": ok})
                executed.append(ToolMessage(content=message, tool_call_id=tc["id"], name=tc["name"], status="success" if ok else "error"))
            else:
                executed.append(next(ordinary_results))

        return {
            **skills,
            "messages": list(executed) + list(rejected),
            "pending_tool_calls": [],
            "rejected_tool_messages": [],
        }

    def post_process(state: AgentState) -> dict:
        return {"final_response": state["messages"][-1].text}

    #  --  条件路由  --
    def should_continue(state: AgentState) -> Literal["tools", "post_process"]:
        last = state["messages"][-1]
        if isinstance(last, AIMessage) and last.tool_calls:
            return "tools"
        return "post_process"

    # --  构建图  --
    builder = StateGraph(AgentState, context_schema=AgentContext)

    builder.add_node("load_context", load_context)
    builder.add_node("prepare_messages", prepare_messages)
    builder.add_node("agent", agent)
    builder.add_node("validate_tool_calls", validate_tool_calls)
    builder.add_node("tools", run_tools)
    builder.add_node("post_process", post_process)

    builder.add_edge(START, "load_context")
    builder.add_edge("load_context", "prepare_messages")
    builder.add_edge("prepare_messages", "agent")

    builder.add_conditional_edges(
        "agent",
        should_continue,
        {"tools": "validate_tool_calls", "post_process": "post_process"}
    )

    builder.add_edge("validate_tool_calls", "tools")
    builder.add_edge("tools", "prepare_messages")
    builder.add_edge("post_process", END)

    return builder.compile(checkpointer=checkpointer)
