"""消息附件导入草稿的纯函数测试。"""

from app.services.message_import_service import MessageImportService


def test_markdown_with_h1_and_h2_is_preserved():
    markdown = "# Python\n\n## 异步\n\n### 事件循环\n\n正文"
    assert MessageImportService._to_draft(markdown) == markdown + "\n"


def test_h2_only_document_gets_a_review_category():
    result = MessageImportService._to_draft("## 异步\n\n正文")
    assert result.startswith("# 待确认分类\n\n")
    assert "## 异步" in result


def test_plain_markdown_gets_category_and_knowledge_point():
    result = MessageImportService._to_draft("正文内容")
    assert result == "# 待确认分类\n\n## 未命名知识点\n\n正文内容\n"


def test_empty_attachment_is_rejected():
    try:
        MessageImportService._to_draft("  ")
    except ValueError as exc:
        assert str(exc) == "附件内容为空"
    else:
        raise AssertionError("空附件必须被拒绝")
