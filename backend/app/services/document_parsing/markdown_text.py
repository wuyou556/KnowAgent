"""移除图片资源引用，尽量保留图注和 Markdown 原文。"""

import re

from markdown_it import MarkdownIt
from markdown_it.common.utils import normalizeReference

from app.exceptions import ConflictError

_PARSER = MarkdownIt("commonmark", {"html": True})
_IMAGE_TAG = re.compile(r"</?(?:img|picture|source)\b(?:[^>\"']|\"[^\"]*\"|'[^']*')*>", re.IGNORECASE)
_IMAGE = re.compile(
    r"(?<!\\)!\[((?:[^\\\[\]\n]|\\[^\n]|\[[^\]\n]*\])*)\]"
    r"(\((?:[^()\n]|\([^()\n]*\))*\)|\[([^\]\n]*)\])?"
)
_CODE = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)")


def remove_image_references(markdown: str, *, strict: bool = False) -> str:
    '''去除markdown中图片引用'''
    if "![" not in markdown and "<" not in markdown:
        return markdown
    env = {}
    tokens = _PARSER.parse(markdown, env)
    references = env.get("references", {})
    protected = {line for token in tokens if token.type in {"fence", "code_block"} and token.map
                 for line in range(*token.map)}
    lines = markdown.splitlines(keepends=True)
    for index, line in enumerate(lines):
        if index in protected:
            continue
        segments = []
        offset = 0
        for code in _CODE.finditer(line):
            segments.extend((_strip(line[offset:code.start()], references), code.group()))
            offset = code.end()
        lines[index] = "".join(segments) + _strip(line[offset:], references)
    text = "".join(lines)
    if strict:
        for token in _PARSER.parse(text):
            for part in (token, *(token.children or [])):
                if part.type == "image" or (part.type in {"html_block", "html_inline"} and _IMAGE_TAG.search(part.content)):
                    raise ConflictError("草稿包含不能自动移除的图片引用，请删除后再确认")
    return text


def _strip(text: str, references: dict) -> str:
    def replacement(image: re.Match) -> str:
        alt, destination, label = image.groups()
        if destination and destination.startswith("("):
            return alt
        if normalizeReference(label or alt) in references:
            return alt
        return image.group()

    return _IMAGE_TAG.sub("", _IMAGE.sub(replacement, text))
