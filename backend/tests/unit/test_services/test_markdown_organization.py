"""验证模型只能通过合法行号组织原文。"""

from uuid import uuid4

import pytest

from app.services.knowledge_import_service import parse_draft_markdown
from app.utils.markdown import extract_content_titles, extract_markdown_sections
from app.workflows.knowledge_import.organize_markdown import MarkdownSource
from app.workflows.knowledge_import.schemas.markdown import MarkdownOrganizationPlan


def make_plan(*points):
    return MarkdownOrganizationPlan.model_validate({"points": points})


def test_render_preserves_blocks_and_same_category_order():
    raw = (
        "# Python\n\n    print('keep indentation')\n\n"
        "````md\n```\n# 代码里的标题\n```\n````\n\n"
        "| 字段 | 值 |\n| --- | --- |\n| name | 1 |\n\n"
        "2）连接池配置\n\n- 预热\n  - 复用\n\n"
        "## C#\n\n> # 引用里的标题\n\n"
        "部署便签。  \n第二行\n\n"
        "### 异步任务\n\n保留主题内容"
    )
    source = MarkdownSource(raw)
    existing = uuid4()

    def point(line, category="existing", **kwargs):
        if category == "existing":
            kwargs["category_id"] = existing
        return {"start_line": source.lines.index(line) + 1, "category": category, **kwargs}

    draft = source.render(make_plan(
        point("# Python"),
        point("2）连接池配置", "new", new_category="数据库", number_prefix="2）"),
        point("## C#"),
        point("部署便签。  ", "pending", title="部署笔记"),
        point("### 异步任务"),
    ), {existing: "编程"})
    parsed = parse_draft_markdown(draft)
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


@pytest.mark.parametrize("line", ["| 数据 |", "  1. 列表项", "## 代码标题", "  > 引用"])
def test_plan_cannot_split_inside_blocks(line):
    raw = "开头\n\n| 表 |\n| --- |\n| 数据 |\n\n- 列表\n\n  1. 列表项\n\n```md\n## 代码标题\n```\n\n> 引用\n  > 引用\n"
    source = MarkdownSource(raw)
    start = source.lines.index(line) + 1
    with pytest.raises(ValueError, match="合法的块起始行"):
        source.render(make_plan({"start_line": 1, "category": "pending"}, {"start_line": start, "category": "pending"}), {})


@pytest.mark.parametrize("raw,prefix", [("2）连接池", "3）"), ("2) 列表项", "2) "), ("2.0 版本", "2.")])
def test_only_the_matching_prefix_of_a_standalone_numbered_line_can_be_removed(raw, prefix):
    source = MarkdownSource(raw)
    with pytest.raises(ValueError, match="序号前缀"):
        source.render(make_plan({"start_line": 1, "category": "pending", "number_prefix": prefix}), {})
    assert parse_draft_markdown(source.fallback()).categories[0].knowledge_points[0].content == raw


def test_reference_definitions_remain_with_their_content():
    raw = "阅读[手册][manual]\n\n## 原标题\n\n[manual]: /manual\n"
    source = MarkdownSource(raw)
    assert source.model_payload({})["allowed_starts"] == [1]
    draft = source.render(make_plan({"start_line": 1, "category": "pending", "title": "手册索引"}), {})
    assert "阅读[手册][manual]" in draft
    assert "### 原标题" in draft
    assert "[manual]: /manual" in draft
