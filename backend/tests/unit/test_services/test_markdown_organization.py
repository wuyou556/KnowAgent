"""验证笔记工作区的原文边界和批量编辑。"""

from uuid import uuid4

import pytest

from app.exceptions import ConflictError
from app.services.knowledge_import_service import parse_draft_markdown
from app.utils.markdown import extract_content_titles, extract_markdown_sections
from app.workflows.knowledge_import.note_workspace import NoteWorkspace, fallback_markdown
from app.workflows.knowledge_import.schemas.markdown import DeleteNote, InsertNote, ReadNote, UpdateNote


def test_move_ranges_and_promote_source_headings_without_rewriting_content():
    raw = (
        "# Python\n\n    print('keep indentation')\n\n"
        "````md\n```\n# 代码里的标题\n```\n````\n\n"
        "| 字段 | 值 |\n| --- | --- |\n| name | 1 |\n\n"
        "2）连接池配置\n\n- 预热\n  - 复用\n\n"
        "## C#\n\n> # 引用里的标题\n\n"
        "部署便签。  \n第二行\n\n"
        "### 异步任务\n\n保留主题内容"
    )
    note = NoteWorkspace(raw, {uuid4(): "编程"})
    result = note.write(InsertNote(v=0, ops=[{"op": "category", "title": "数据库"}]))
    assert result == {"v": 1, "ids": ["n1"]}
    note.write(InsertNote(v=1, ops=[
        {"op": "point", "category": "n1"},
        {"op": "point", "category": "c1"},
        {"op": "point", "category": "c0", "title": "部署笔记"},
        {"op": "point", "category": "c1"},
    ]))
    note.write(UpdateNote(v=2, ops=[
        {"op": "point", "id": "p1", "category": "c1", "heading": "b1"},
        {"op": "move", "id": "b5", "through": "b6", "point": "p2"},
        {"op": "point", "id": "p2", "heading": "b5"},
        {"op": "move", "id": "b7", "through": "b8", "point": "p3"},
        {"op": "point", "id": "p3", "heading": "b7"},
        {"op": "move", "id": "b9", "point": "p4"},
        {"op": "move", "id": "b10", "through": "b11", "point": "p5"},
        {"op": "point", "id": "p5", "heading": "b10"},
    ]))
    parsed = parse_draft_markdown(note.render())
    assert [item.title for item in parsed.categories] == ["编程", "数据库", "待定"]
    python, csharp, async_point = parsed.categories[0].knowledge_points
    assert [python.title, csharp.title, async_point.title] == ["Python", "C#", "异步任务"]
    assert python.content.startswith("    print('keep indentation')\n")
    assert "````md\n```\n# 代码里的标题\n```\n````" in python.content
    assert "| 字段 | 值 |\n| --- | --- |\n| name | 1 |" in python.content
    assert csharp.content == "> # 引用里的标题"
    pool = parsed.categories[1].knowledge_points[0]
    assert (pool.title, pool.content) == ("连接池配置", "- 预热\n  - 复用")
    assert parsed.categories[2].knowledge_points[0].content == "部署便签。  \n第二行"
    assert extract_content_titles(python.content) == []
    assert [section["chapter_key"] for section in extract_markdown_sections(python.content)] == ["preamble"]


def test_failed_batch_and_stale_version_leave_workspace_unmodified():
    note = NoteWorkspace("正文", {})
    before = note.snapshot()
    with pytest.raises(ConflictError, match="分类 ID 不存在"):
        note.write(InsertNote(v=0, ops=[
            {"op": "category", "title": "数据库"}, {"op": "point", "category": "不存在"},
        ]))
    assert note.snapshot() == before
    assert note.write(InsertNote(v=0, ops=[{"op": "category", "title": "数据库"}]))["ids"] == ["n1"]
    with pytest.raises(ConflictError, match="版本冲突"):
        note.write(UpdateNote(v=0, ops=[{"op": "point", "id": "p1", "title": "便签"}]))
    assert note.v == 1


def test_delete_requires_exact_duplicate_and_preserves_the_kept_block():
    note = NoteWorkspace("部署说明\n\n部署说明\n\n不同说明\n\n第 2 页", {})
    with pytest.raises(ConflictError, match="完全相同"):
        note.write(DeleteNote(v=0, ops=[
            {"id": "b2", "reason": "duplicate", "keep": "b1"},
            {"id": "b3", "reason": "duplicate", "keep": "b1"},
        ]))
    assert "b2" in note.blocks
    note.write(DeleteNote(v=0, ops=[{"id": "b2", "reason": "duplicate", "keep": "b1"}, {"id": "b4", "reason": "noise"}]))
    with pytest.raises(ConflictError, match="需要保留"):
        note.write(UpdateNote(v=1, ops=[{"op": "replace", "id": "b1", "old": "说", "new": "说法"}]))
    note.write(UpdateNote(v=1, ops=[{"op": "point", "id": "p1", "title": "部署"}]))
    assert note.render().count("部署说明") == 1
    assert "第 2 页" not in note.render()


@pytest.mark.parametrize("raw", ["2) 列表项", "2.0 版本", "| 标题 |\n| --- |\n| 正文 |", "```md\n## 正文\n```"])
def test_complex_blocks_cannot_be_treated_as_promotable_titles(raw):
    note = NoteWorkspace(raw, {})
    with pytest.raises(ConflictError, match="原文标题"):
        note.write(UpdateNote(v=0, ops=[{"op": "point", "id": "p1", "heading": "b1"}]))
    assert parse_draft_markdown(fallback_markdown(raw)).categories[0].knowledge_points[0].content == raw


def test_reference_definitions_remain_with_original_text():
    raw = "阅读[手册][manual]\n\n## 原标题\n\n[manual]: /manual\n"
    note = NoteWorkspace(raw, {})
    assert list(note.source) == ["b1"]
    with pytest.raises(ConflictError, match="普通段落"):
        note.write(UpdateNote(v=0, ops=[{"op": "replace", "id": "b1", "old": "手册", "new": "文档"}]))
    note.write(UpdateNote(v=0, ops=[{"op": "point", "id": "p1", "title": "手册索引"}]))
    assert note.render().endswith(raw.replace("## 原标题", "### 原标题"))


def test_read_is_bounded_and_original_spacing_survives_local_edit():
    raw = "较长段落含错别宇。" * 150 + "\n \n\n> 引用\n"
    note = NoteWorkspace(raw, {})
    snippet = note.read(ReadNote(mode="blocks", ids=["b1"]))["blocks"][0]
    assert len(snippet["text"]) == snippet["next"] == 600
    assert note.read(ReadNote(mode="search", query="引用"))["matches"][0]["id"] == "b2"
    note.write(UpdateNote(v=0, ops=[{"op": "point", "id": "p1", "title": "阅读笔记"}]))
    assert note.render().endswith(raw)


def test_insert_local_replacement_and_delete_empty_point():
    note = NoteWorkspace("说明一下错别宇出现在这里。", {})
    note.write(InsertNote(v=0, ops=[{"op": "point", "category": "c0"},
                                  {"op": "block", "point": "p1", "text": "### 补充"}]))
    note.write(DeleteNote(v=1, ops=[{"id": "p2", "reason": "empty"}]))
    with pytest.raises(ConflictError, match="修改范围过大"):
        note.write(UpdateNote(v=2, ops=[{"op": "replace", "id": "b1", "old": note.source["b1"].text, "new": "重写"}]))
    note.write(UpdateNote(v=2, ops=[{"op": "point", "id": "p1", "title": "说明"},
                                  {"op": "replace", "id": "b1", "old": "别宇", "new": "别字"}]))
    assert note.render().endswith("说明一下错别字出现在这里。\n\n### 补充\n")


def test_render_rejects_moved_unclosed_fence_swallowing_another_point():
    note = NoteWorkspace("第一段\n\n```\n未闭合代码块", {})
    note.write(InsertNote(v=0, ops=[{"op": "point", "title": "第二点", "category": "c0"}]))
    note.write(UpdateNote(v=1, ops=[{"op": "point", "id": "p1", "title": "第一点"},
                                  {"op": "move", "id": "b1", "point": "p2"}]))
    with pytest.raises(ConflictError, match="无法按知识点分段"):
        note.render()


@pytest.mark.asyncio
async def test_deepseek_wire_protocol_and_serialized_tool_versions(monkeypatch):
    import json

    import httpx

    from app.llm import client as llm_client
    from app.workflows.knowledge_import.organize_markdown import organize_note

    requests = []

    def respond(request):
        payload = json.loads(request.content)
        requests.append(payload)
        if len(requests) == 1:
            calls = []
            for call_id, title in (("accepted", "第一标题"), ("stale", "旧版本标题")):
                args = {"v": 0, "ops": [{"op": "point", "id": "p1", "title": title}]}
                calls.append({"id": call_id, "type": "function", "function": {
                    "name": "note_update", "arguments": json.dumps(args, ensure_ascii=False),
                }})
            message = {"role": "assistant", "content": None, "tool_calls": calls}
            reason = "tool_calls"
        else:
            message = {"role": "assistant", "content": "完成"}
            reason = "stop"
        return httpx.Response(200, json={
            "id": "chatcmpl-test", "object": "chat.completion", "created": 0, "model": "deepseek-v4-flash",
            "choices": [{"index": 0, "message": message, "finish_reason": reason}],
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        model_type = llm_client.DeepSeekChatModel

        def make_model(**kwargs):
            return model_type(**(kwargs | {"api_key": "test", "http_async_client": client,
                                          "base_url": "https://example.invalid"}))

        monkeypatch.setattr(llm_client, "DeepSeekChatModel", make_model)
        result = await organize_note(llm_client.create_note_editor_model(), "原文不变。", {})
    assert result == "# 待定\n\n## 第一标题\n\n原文不变。\n"
    assert len(requests) == 2
    assert requests[0]["thinking"] == {"type": "disabled"}
    assert requests[0]["max_tokens"] == 1024
    assert "max_completion_tokens" not in requests[0]
    assert {item["function"]["name"] for item in requests[0]["tools"]} == {
        "note_read", "note_insert", "note_delete", "note_update",
    }
    responses = requests[1]["messages"][-2:]
    assert [message["tool_call_id"] for message in responses] == ["accepted", "stale"]
    assert json.loads(responses[0]["content"]) == {"v": 1, "ids": ["p1"]}
    assert json.loads(responses[1]["content"])["error"].startswith("版本冲突")


def test_render_rejects_competing_list_blocks_that_would_merge():
    note = NoteWorkspace("- 第一组\n\n中间段落\n\n- 第二组", {})
    note.write(UpdateNote(v=0, ops=[{"op": "point", "id": "p1", "title": "列表"},
                                  {"op": "move", "id": "b2", "point": "p1"}]))
    with pytest.raises(ConflictError, match="合并或分裂"):
        note.render()
