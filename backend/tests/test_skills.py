import asyncio
from uuid import uuid4
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from app.agent.context import AgentContext
from app.agent.graph import build_graph
from app.agent.skills.manager import SkillManager
from app.agent.skills.registry import SkillsRegistry
from tests.agent_fakes import make_llm


def test_activation_version_and_isolation(tmp_path):
    root = tmp_path / 'skills'; path = root / 'learn' / 'SKILL.md'; path.parent.mkdir(parents=True)
    path.write_text('---\nname: learn\ndescription: 学习方法\n---\n版本一正文', encoding='utf-8')
    manager = SkillManager(root, tmp_path / 'snapshots', SkillsRegistry.discover(root))
    uid, sid = uuid4(), uuid4(); ctx = AgentContext(uid, sid)
    cfg = {'configurable': {'thread_id': f'{uid}:{sid}'}}; saver = InMemorySaver()
    llm = make_llm([AIMessage(content='', tool_calls=[{'name':'activate_skill','args':{'name':'learn'},'id':'1'}]), AIMessage(content='完成')])
    async def run():
        result = await build_graph(llm, checkpointer=saver, skill_manager=manager).ainvoke({'messages':[HumanMessage('学习')], 'session_id':str(sid)},cfg,context=ctx)
        assert result['active_skills'] == ['learn']
        assert '版本一正文' not in str((await saver.aget_tuple(cfg)).checkpoint)
        assert '版本一正文' not in llm.calls[0][0].content
        assert '版本一正文' in llm.calls[1][0].content
        path.write_text('---\nname: learn\ndescription: 学习方法\n---\n版本二正文',encoding='utf-8')
        restored = SkillManager(root, tmp_path / 'snapshots', SkillsRegistry.discover(root))
        llm2 = make_llm([AIMessage(content='',tool_calls=[{'name':'deactivate_skill','args':{'name':'learn'},'id':'2'}]), AIMessage(content='完成')])
        result2 = await build_graph(llm2,checkpointer=saver,skill_manager=restored).ainvoke({'messages':[HumanMessage('切换任务')], 'session_id':str(sid)},cfg,context=ctx)
        assert '版本一正文' in llm2.calls[0][0].content and '版本一正文' not in llm2.calls[1][0].content
        assert not result2['active_skills'] and result2['loaded_skills'] == result['loaded_skills']
        uid2, sid2 = uuid4(), uuid4(); cfg2 = {'configurable':{'thread_id':f'{uid2}:{sid2}'}}
        llm3 = make_llm([AIMessage(content='',tool_calls=[{'name':'activate_skill','args':{'name':'learn'},'id':'3'}]),AIMessage(content='完成')])
        await build_graph(llm3,checkpointer=saver,skill_manager=restored).ainvoke({'messages':[HumanMessage('学习')], 'session_id':str(sid2)},cfg2,context=AgentContext(uid2,sid2))
        assert '版本二正文' in llm3.calls[1][0].content
    asyncio.run(run())


def test_invalid_skill_and_missing_context_do_not_activate(tmp_path):
    root = tmp_path / 'skills'; path = root / 'learn' / 'SKILL.md'; path.parent.mkdir(parents=True)
    path.write_text('---\nname: learn\ndescription: 学习方法\n---\n正文', encoding='utf-8')
    manager = SkillManager(root, tmp_path / 'snapshots', SkillsRegistry.discover(root))
    llm = make_llm([AIMessage(content='',tool_calls=[{'name':'activate_skill','args':{'name':'../learn'},'id':'1'}]),AIMessage(content='完成')])
    async def run():
        result = await build_graph(llm,skill_manager=manager).ainvoke({'messages':[HumanMessage('学习')], 'session_id':'x'})
        assert not result['active_skills'] and not result['loaded_skills']
        assert next(m for m in result['messages'] if m.type == 'tool').status == 'error'
    asyncio.run(run())
