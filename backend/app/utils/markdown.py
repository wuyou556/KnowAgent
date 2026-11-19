"""用于知识持久化的小型、确定性 Markdown 辅助函数。"""

import re


_ATX_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$")
_SETEXT_HEADING = re.compile(r"^ {0,3}(=+|-+)\s*$")


def _heading_title(raw: str) -> str:
    title = raw.strip()
    if title.endswith("#"):
        title = title.rstrip("#").rstrip()
    return title


def extract_content_titles(markdown: str) -> list[dict]:
    """Extract ordered heading metadata while ignoring fenced code blocks."""
    lines = markdown.splitlines()
    headings: list[tuple[int, str]] = []
    in_fence = False
    fence_marker = ""
    index = 0

    while index < len(lines):
        line = lines[index]
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            marker = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif marker == fence_marker:
                in_fence = False
            index += 1
            continue

        if not in_fence:
            match = _ATX_HEADING.match(line)
            if match:
                title = _heading_title(match.group(2))
                if title:
                    headings.append((len(match.group(1)), title))
                    index += 1
                    continue

            if index + 1 < len(lines) and line.strip() and _SETEXT_HEADING.match(lines[index + 1]):
                marker = lines[index + 1].strip()[0]
                headings.append((1 if marker == "=" else 2, line.strip()))
                index += 2
                continue

        index += 1

    stack: list[tuple[int, str]] = []
    result: list[dict] = []
    for order, (level, title) in enumerate(headings, start=1):
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
        result.append(
            {
                "chapter_key": str(order),
                "title": title,
                "level": level,
                "path": [item[1] for item in stack],
                "order": order,
            }
        )
    return result


def extract_markdown_sections(markdown: str) -> list[dict]:
    """Split headings into non-overlapping direct sections; keep any preamble."""
    lines = markdown.splitlines(keepends=True)
    starts = []
    fence_char = None
    fence_length = 0
    i = 0
    while i < len(lines):
        line = lines[i].rstrip("\r\n")
        fence = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence:
            marker = fence.group(1)
            if fence_char is None:
                fence_char, fence_length = marker[0], len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_length and not line[fence.end():].strip():
                fence_char = None
            i += 1
            continue
        if fence_char is None:
            match = _ATX_HEADING.match(line)
            if match and _heading_title(match.group(2)):
                starts.append(i)
            elif i + 1 < len(lines) and line.strip() and _SETEXT_HEADING.match(lines[i + 1].rstrip("\r\n")):
                starts.append(i)
                i += 1
        i += 1
    titles = extract_content_titles(markdown)
    if len(starts) != len(titles):
        raise ValueError("Markdown 标题解析不一致，无法生成 Chunk")
    result = []
    if not starts:
        return [{"chapter_key": "preamble", "title": "", "path": [], "markdown": markdown}] if markdown.strip() else []
    if ''.join(lines[:starts[0]]).strip():
        result.append({"chapter_key": "preamble", "title": "", "path": [], "markdown": ''.join(lines[:starts[0]])})
    for index, (start, title) in enumerate(zip(starts, titles)):
        end = starts[index + 1] if index + 1 < len(starts) else len(lines)
        result.append({**title, "markdown": ''.join(lines[start:end])})
    return result
