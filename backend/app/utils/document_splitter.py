"""Conservative heading extraction for source import, preserving original slices."""
import re
from app.utils.markdown import _ATX_HEADING, _SETEXT_HEADING, _heading_title


class UnsafeMarkdown(ValueError):
    pass


def split_h2_document(markdown: str) -> list[dict]:
    lines = markdown.splitlines(keepends=True)
    boundaries = []
    fence_char = None
    fence_length = 0
    i = 0
    while i < len(lines):
        line = lines[i].rstrip('\r\n')
        fence = re.match(r'^ {0,3}(`{3,}|~{3,})', line)
        if fence:
            mark = fence.group(1)
            if fence_char is None:
                fence_char, fence_length = mark[0], len(mark)
            elif mark[0] == fence_char and len(mark) >= fence_length and not line[fence.end():].strip():
                fence_char = None
            i += 1
            continue
        if fence_char is not None:
            i += 1
            continue
        match = _ATX_HEADING.match(line)
        level, title, width = None, None, 1
        if match:
            level, title = len(match.group(1)), _heading_title(match.group(2))
        elif i + 1 < len(lines) and line.strip() and _SETEXT_HEADING.match(lines[i + 1].rstrip('\r\n')):
            level = 1 if lines[i + 1].strip().startswith('=') else 2
            title, width = line.strip(), 2
        if level in (1, 2) and title:
            boundaries.append((i, i + width, level, title))
        i += width
    if fence_char:
        raise UnsafeMarkdown('Markdown 代码围栏未闭合')
    if not boundaries or not any(item[2] == 2 for item in boundaries):
        raise UnsafeMarkdown('未发现有效 H2 标题')
    if ''.join(lines[:boundaries[0][0]]).strip():
        raise UnsafeMarkdown('文档前言无法归属知识点')
    result, h1 = [], None
    for index, (start, heading_end, level, title) in enumerate(boundaries):
        end = boundaries[index + 1][0] if index + 1 < len(boundaries) else len(lines)
        if level == 1:
            h1 = title
            if ''.join(lines[heading_end:end]).strip():
                raise UnsafeMarkdown('H1 下存在无法归属的正文')
        else:
            result.append({'heading_id': f'h{len(result) + 1}', 'level': 2, 'title': title,
                           'path': ([h1] if h1 else []) + [title], 'order': len(result) + 1,
                           'content': ''.join(lines[start:end]).strip()})
    return result
