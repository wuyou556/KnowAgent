"""用于知识持久化的小型、确定性 Markdown 辅助函数。"""

import re
from dataclasses import dataclass

from markdown_it import MarkdownIt


_BLOCK_PARSER = MarkdownIt().enable("table")


@dataclass(frozen=True)
class MarkdownHeading:
    end: int
    level: int
    title: str
    atx: bool


def split_markdown_lines(markdown: str) -> list[str]:
    """按 Markdown 的换行规则切分，保留正文中的其他字符。"""
    return markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def strip_blank_lines(lines: list[str]) -> str:
    """清除首尾空行，保留首行缩进和正文行末空格。"""
    start, end = 0, len(lines)
    while start < end and not lines[start].strip(" \t"):
        start += 1
    while end > start and not lines[end - 1].strip(" \t"):
        end -= 1
    return "\n".join(lines[start:end])


@dataclass(frozen=True)
class MarkdownBlock:
    start: int
    end: int
    kind: str
    heading: MarkdownHeading | None


def parse_markdown_block_details(markdown: str) -> tuple[list[MarkdownBlock], bool]:
    """返回顶层块的行区间、类型和标题，以及全文是否有引用定义。"""
    env = {}
    tokens = _BLOCK_PARSER.parse(markdown, env)
    blocks = []
    for index, token in enumerate(tokens):
        if token.level != 0 or token.map is None:
            continue
        start, end = token.map
        heading = None
        if token.type == "heading_open":
            heading = MarkdownHeading(end, int(token.tag[1]), tokens[index + 1].content, token.markup.startswith("#"))
        blocks.append(MarkdownBlock(start, end, token.type.removesuffix("_open"), heading))
    return blocks, bool(env.get("references"))


def parse_markdown_blocks(markdown: str) -> tuple[list[tuple[int, int, MarkdownHeading | None]], bool]:
    """返回顶层块的原文行区间、标题和全文是否有引用定义。"""
    blocks, references = parse_markdown_block_details(markdown)
    return [(block.start, block.end, block.heading) for block in blocks], references


def _outline(markdown: str) -> list[tuple[int, dict]]:
    blocks, _ = parse_markdown_blocks(markdown)
    stack: list[tuple[int, str]] = []
    result = []
    for start, _, heading in blocks:
        if heading is None or not heading.title.strip():
            continue
        level, title = heading.level, heading.title.strip()
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
        order = len(result) + 1
        result.append((start, {
            "chapter_key": str(order),
            "title": title,
            "level": level,
            "path": [item[1] for item in stack],
            "order": order,
        }))
    return result


def extract_content_titles(markdown: str) -> list[dict]:
    """返回顶层标题的有序目录，忽略代码和其他容器内部的标题。"""
    return [item for _, item in _outline(markdown)]


def extract_markdown_sections(markdown: str) -> list[dict]:
    """在顶层一级和二级标题处分段，保留前言和原始行尾。"""
    lines = re.findall(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$", markdown)
    starts = [(start, title) for start, title in _outline(markdown) if title["level"] <= 2]
    result = []
    preamble_end = starts[0][0] if starts else len(lines)
    preamble = "".join(lines[:preamble_end])
    if preamble.strip():
        result.append({"chapter_key": "preamble", "title": "", "path": [], "markdown": preamble})

    ends = [start for start, _ in starts[1:]] + [len(lines)]
    for (start, title), end in zip(starts, ends):
        result.append({**title, "markdown": "".join(lines[start:end])})
    return result
