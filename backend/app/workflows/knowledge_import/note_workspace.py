"""一次附件整理使用的内存工作区。"""

import re
from copy import copy
from dataclasses import dataclass, field, replace
from uuid import UUID

from app.exceptions import ConflictError
from app.services.document_parsing.markdown_text import remove_image_references
from app.services.knowledge_import_service import (
    DEFAULT_POINT_TITLES, PENDING_CATEGORY, UNNAMED_POINT_TITLE, parse_draft_markdown,
)
from app.utils.markdown import parse_markdown_block_details, split_markdown_lines, strip_blank_lines
from app.workflows.knowledge_import.schemas.markdown import (
    DeleteBlock, DeleteNote, EditBlock, InsertBlock, InsertCategory, InsertNote, InsertPoint,
    MoveBlocks, ReadNote, UpdateNote, UpdatePoint,
)

_MAX_SOURCE = 120_000
_MAX_BLOCKS = 1_500
_MAX_POINTS = 64
_MAX_CATEGORIES = 24
_PAGE = 16
_PREVIEW = 64
_EXCERPT = 600
_NUMBER = re.compile(r"^ {0,3}[0-9]{1,9}[)）、．][ \t]*")
_PAGE_NUMBER = re.compile(r"(?:(?:第\s*[0-9]{1,6}\s*页)|(?:page\s+[0-9]{1,6}(?:\s*(?:of|/)\s*[0-9]{1,6})?))", re.I)


def _check_title(title: str) -> str:
    title = title.strip()
    if not title or len(title) > 200 or len(title.splitlines()) != 1 or "\x00" in title:
        raise ConflictError("标题必须为一行且不超过 200 字符")
    if remove_image_references(title, strict=True) != title:
        raise ConflictError("标题不能包含图片引用")
    return title


def _heading(level: int, title: str) -> str:
    closing = " #" if title.endswith("#") else ""
    return f"{'#' * level} {title}{closing}"


def _body_text(lines: list[str], headings: list[int]) -> str:
    body = lines.copy()
    for index in headings:
        body[index] = re.sub(r"^( {0,3})#{1,2}(?=[ \t]|$)", r"\g<1>###", body[index], count=1)
    return strip_blank_lines(body)


def fallback_markdown(markdown: str) -> str:
    """保留原文，仅把顶层 H1/H2 降为正文小标题。"""
    lines = split_markdown_lines(markdown)
    details, _ = parse_markdown_block_details(markdown)
    headings = [block.start for block in details if block.heading and block.heading.atx and block.heading.level < 3]
    body = _body_text(lines, headings)
    return f"# {PENDING_CATEGORY}\n\n## {UNNAMED_POINT_TITLE}\n\n{body}\n"


@dataclass(frozen=True)
class NoteBlock:
    text: str
    kind: str
    body: str
    title: str | None = None


def _source_blocks(markdown: str) -> tuple[dict[str, NoteBlock], dict[tuple[str, str], str]]:
    if len(markdown) > _MAX_SOURCE:
        raise ConflictError("原文超过整理工作区大小限制")
    original = split_markdown_lines(markdown)
    details, references = parse_markdown_block_details(markdown)
    if references:
        # 引用定义可能不在块映射中，全文保持为同一个块。
        headings = [block.start for block in details if block.heading and block.heading.atx and block.heading.level < 3]
        text = strip_blank_lines(original)
        return {"b1": NoteBlock(text, "references", _body_text(original, headings))}, {}

    ranges = []
    cursor = 0
    for block in details:
        if block.start < cursor:
            raise ConflictError("无法确定原文块的边界")
        if block.start > cursor:
            ranges.append((cursor, block.start, "unmapped", None))
        ranges.append((block.start, block.end, block.kind, block.heading))
        cursor = block.end
    ranges.append((cursor, len(original), "unmapped", None))

    blocks, joins = {}, {}
    previous, previous_end = None, 0
    for start, end, kind, heading in ranges:
        while start < end and not original[start].strip(" \t"):
            start += 1
        while end > start and not original[end - 1].strip(" \t"):
            end -= 1
        if start == end:
            continue
        text = "\n".join(original[start:end])
        title = heading.title.strip() if heading else None
        if kind == "paragraph" and start + 1 == end and (prefix := _NUMBER.match(text)):
            title = text[prefix.end():].strip()
        headings = [0] if heading and heading.atx and heading.level < 3 else []
        key = f"b{len(blocks) + 1}"
        blocks[key] = NoteBlock(text, kind, _body_text(original[start:end], headings), title)
        if previous is not None:
            joins[previous, key] = "\n" + "".join(line + "\n" for line in original[previous_end:start])
        previous, previous_end = key, end
    if not blocks or len(blocks) > _MAX_BLOCKS:
        raise ConflictError("原文块数量超出整理范围")
    return blocks, joins


def _short_text(text: str, *, new_block: bool = False) -> NoteBlock:
    if not text.strip() or "\x00" in text:
        raise ConflictError("内容为空或包含空字符")
    if remove_image_references(text, strict=True) != text:
        raise ConflictError("编辑内容不能加入图片引用")
    details, references = parse_markdown_block_details(text)
    if not references and len(details) == 1 and details[0].start == 0 and details[0].end == len(split_markdown_lines(text)):
        block = details[0]
        if block.kind == "paragraph" or (new_block and block.heading and block.heading.atx and block.heading.level >= 3):
            return NoteBlock(text, block.kind, text)
    raise ConflictError("只允许写入普通段落或新增 H3 至 H6 小标题")


@dataclass
class NotePoint:
    title: str
    category: str
    blocks: list[str] = field(default_factory=list)
    heading: str | None = None


class NoteWorkspace:
    def __init__(self, markdown: str, categories: dict[UUID, str]):
        self.source, self.joins = _source_blocks(markdown)
        self.blocks = self.source.copy()
        self.categories = {"c0": PENDING_CATEGORY}
        self.categories.update({f"c{i}": title for i, title in enumerate(categories.values(), 1)})
        self.points = {"p1": NotePoint(UNNAMED_POINT_TITLE, "c0", list(self.blocks))}
        self.deleted: dict[str, str | None] = {}
        self.edit_cost: dict[str, int] = {}
        self.v = 0
        self.next_added = 1
        self.next_point = 2
        self.next_category = 1

    def _point(self, key: str) -> NotePoint:
        if key not in self.points:
            raise ConflictError("知识点 ID 不存在")
        return self.points[key]

    def _block(self, key: str) -> NoteBlock:
        if key not in self.blocks:
            raise ConflictError("块 ID 不存在")
        return self.blocks[key]

    def _category(self, key: str) -> str:
        if key not in self.categories:
            raise ConflictError("分类 ID 不存在，请先查询或提出分类")
        return _check_title(self.categories[key])

    def _owner(self, key: str) -> NotePoint:
        for point in self.points.values():
            if key in point.blocks:
                return point
        raise ConflictError("块不在可编辑的正文中")

    def _row(self, key: str) -> dict:
        block = self.blocks[key]
        return {"id": key, "type": block.kind, "text": (block.title or block.text)[:_PREVIEW]}

    def _page(self, name: str, rows: list, offset: int) -> dict:
        end = offset + _PAGE
        return {"v": self.v, name: rows[offset:end], "next": end if end < len(rows) else None}

    def read(self, args: ReadNote) -> dict:
        if args.mode == "categories":
            query = (args.query or "").strip().lower()
            rows = [[key, title[:200]] for key, title in self.categories.items() if query in title.lower()]
            return self._page("categories", rows, args.offset)
        if args.mode == "blocks":
            if not args.ids:
                raise ConflictError("读取块时必须指定块 ID")
            result = []
            for key in args.ids:
                text = self._block(key).text
                end = args.offset + _EXCERPT
                result.append({"id": key, "text": text[args.offset:end], "next": end if end < len(text) else None})
            return {"v": self.v, "blocks": result}
        points = {args.point: self._point(args.point)} if args.point else self.points
        ids = [(owner, key) for owner, point in points.items() for key in point.blocks]
        if args.mode == "search":
            if not args.query or not args.query.strip():
                raise ConflictError("请输入要搜索的文字")
            rows = []
            term = re.compile(re.escape(args.query), re.IGNORECASE)
            for owner, key in ids:
                text = self.blocks[key].text
                if match := term.search(text):
                    index = match.start()
                    rows.append({"p": owner, "id": key, "text": text[max(0, index - 16):index + _PREVIEW]})
            return self._page("matches", rows, args.offset)
        return self._page("items", [
            {"p": key, "c": point.category, "title": point.title, "count": len(point.blocks),
             **({"heading": point.heading} if point.heading else {})}
            for key, point in points.items()
        ] + [{"p": owner, **self._row(key)} for owner, key in ids], args.offset)

    def snapshot(self) -> dict:
        return {"catalog": self.read(ReadNote(mode="catalog")), "categories": self.read(ReadNote(mode="categories"))}

    def write(self, args: InsertNote | DeleteNote | UpdateNote) -> dict:
        if args.v != self.v:
            raise ConflictError("版本冲突，请使用返回的当前版本重试")
        # 原文和块对象不可变，仅复制一次批次涉及的可变索引。
        staged = copy(self)
        staged.blocks = self.blocks.copy()
        staged.categories = self.categories.copy()
        staged.points = {key: replace(point, blocks=point.blocks.copy()) for key, point in self.points.items()}
        staged.deleted = self.deleted.copy()
        staged.edit_cost = self.edit_cost.copy()
        if isinstance(args, InsertNote):
            operation = staged._insert
        elif isinstance(args, DeleteNote):
            operation = staged._delete
        else:
            operation = staged._update
        changed = []
        for op in args.ops:
            ids = operation(op)
            changed.extend(ids if isinstance(ids, list) else [ids])
        self.__dict__.update(staged.__dict__)
        self.v += 1
        return {"v": self.v, "ids": changed}

    @staticmethod
    def _index(point: NotePoint, after: str | None) -> int:
        if after is None:
            return len(point.blocks)
        if after == "start":
            return 0
        if after not in point.blocks:
            raise ConflictError("定位块不在目标知识点的正文中")
        return point.blocks.index(after) + 1

    def _insert(self, op: InsertCategory | InsertPoint | InsertBlock) -> str:
        if isinstance(op, InsertCategory):
            title = _check_title(op.title)
            for key, current in self.categories.items():
                if title.lower() == current.strip().lower():
                    return key
            if self.next_category > _MAX_CATEGORIES:
                raise ConflictError("提出的新分类已达到数量上限")
            key = f"n{self.next_category}"
            self.next_category += 1
            self.categories[key] = title
        elif isinstance(op, InsertPoint):
            if len(self.points) >= _MAX_POINTS:
                raise ConflictError("知识点已达到数量上限")
            self._category(op.category)
            title = _check_title(op.title) if op.title is not None else UNNAMED_POINT_TITLE
            key = f"p{self.next_point}"
            self.next_point += 1
            self.points[key] = NotePoint(title, op.category)
        else:
            point = self._point(op.point)
            index = self._index(point, op.after)
            block = _short_text(op.text.strip("\r\n"), new_block=True)
            key = f"a{self.next_added}"
            self.next_added += 1
            self.blocks[key] = block
            point.blocks.insert(index, key)
        return key

    def _delete(self, op: DeleteBlock) -> str:
        if op.reason == "empty":
            point = self._point(op.id)
            if point.blocks or point.heading or op.keep is not None:
                raise ConflictError("只允许删除空知识点")
            del self.points[op.id]
            return op.id
        block = self._block(op.id)
        point = self._owner(op.id)
        if op.id not in self.source:
            if op.reason != "added" or op.keep is not None:
                raise ConflictError("新增块只能使用 added 原因删除")
        elif op.reason == "duplicate" and op.keep and op.keep != op.id:
            kept = self._block(op.keep)
            self._owner(op.keep)
            if (block.kind not in {"heading", "paragraph"} or op.keep not in self.source
                    or kept != block or block != self.source[op.id] or kept != self.source[op.keep]):
                raise ConflictError("只有完全相同的原文段落或标题可以去重")
            self.deleted[op.id] = op.keep
        elif op.reason == "noise" and op.keep is None and block.kind == "paragraph" and _PAGE_NUMBER.fullmatch(block.text.strip()):
            if block != self.source[op.id]:
                raise ConflictError("修改后的原文块不能作为噪声删除")
            self.deleted[op.id] = None
        else:
            raise ConflictError("原文只允许删除确认重复的块或独立页码")
        if op.id in self.deleted.values():
            raise ConflictError("不能删除去重后需要保留的原文块")
        point.blocks.remove(op.id)
        del self.blocks[op.id]
        return op.id

    def _update(self, op: UpdatePoint | MoveBlocks | EditBlock) -> str | list[str]:
        if isinstance(op, UpdatePoint):
            point = self._point(op.id)
            if op.title is None and op.category is None and op.heading is None:
                raise ConflictError("请指定要修改的标题或分类")
            if op.heading is not None:
                block = self._block(op.heading)
                if (point.heading is not None or op.title is not None or point.blocks[:1] != [op.heading]
                        or op.heading not in self.source or block != self.source[op.heading] or not block.title):
                    raise ConflictError("只能将知识点首个未修改的原文标题提升为知识点标题")
                point.title = _check_title(block.title)
                point.heading = point.blocks.pop(0)
            if op.title is not None:
                if point.heading is not None:
                    raise ConflictError("不能改写已提升的原文标题")
                point.title = _check_title(op.title)
            if op.category is not None:
                self._category(op.category)
                point.category = op.category
        elif isinstance(op, MoveBlocks):
            origin = self._owner(op.id)
            target = self._point(op.point)
            start = origin.blocks.index(op.id)
            end = op.through or op.id
            if end not in origin.blocks or origin.blocks.index(end) < start:
                raise ConflictError("移动范围必须是同一知识点内按顺序排列的连续块")
            stop = origin.blocks.index(end) + 1
            moving = origin.blocks[start:stop]
            if op.after in moving:
                raise ConflictError("定位块不能位于移动范围内")
            del origin.blocks[start:stop]
            position = self._index(target, op.after)
            target.blocks[position:position] = moving
            return [op.id, end] if end != op.id else op.id
        else:
            block = self._block(op.id)
            self._owner(op.id)
            first = block.text.find(op.old)
            if (block.kind != "paragraph" or first < 0 or block.text.find(op.old, first + 1) >= 0
                    or len(op.old.splitlines()) != 1 or len(op.new.splitlines()) != 1
                    or any(c in op.old + op.new for c in "\r\n\x00") or op.old == op.new):
                raise ConflictError("仅能替换普通段落中唯一匹配的单行文字")
            if op.id in self.source:
                if op.id in self.deleted.values():
                    raise ConflictError("不能改写去重后需要保留的原文块")
                budget = min(160, len(self.source[op.id].text.strip()) // 2)
                cost = self.edit_cost.get(op.id, 0) + max(len(op.old), len(op.new))
                if cost > budget:
                    raise ConflictError("修改范围过大，请缩小到有问题的文字")
                self.edit_cost[op.id] = cost
            self.blocks[op.id] = _short_text(block.text.replace(op.old, op.new, 1))
        return op.id

    def _point_body(self, point: NotePoint) -> str:
        parts = []
        expected = set()
        line = 0
        for index, key in enumerate(point.blocks):
            if index:
                separator = self.joins.get((point.blocks[index - 1], key), "\n\n")
                parts.append(separator)
                line += separator.count("\n")
            block = self.blocks[key]
            parts.append(block.body)
            end = line + block.body.count("\n")
            if block.kind not in {"paragraph", "references", "unmapped"}:
                expected.add((line, end + 1, block.kind))
            line = end
        body = "".join(parts)
        if expected:
            # 新邻接关系不能把列表、表格或代码与其他块合并。
            lines = split_markdown_lines(body)
            details, _ = parse_markdown_block_details(body)
            actual = set()
            for detail in details:
                end = detail.end
                while end > detail.start and not lines[end - 1].strip(" \t"):
                    end -= 1
                actual.add((detail.start, end, detail.kind))
            if not expected <= actual:
                raise ConflictError("移动后的复杂 Markdown 块与其他内容发生合并或分裂")
        return body

    def render(self) -> str:
        # 校验每个原文块恰好出现一次，或有通过校验的删除记录。
        ids = [key for point in self.points.values() for key in point.blocks]
        ids.extend(point.heading for point in self.points.values() if point.heading)
        if (len(ids) != len(set(ids)) or set(ids) != self.blocks.keys() or self.deleted.keys() & self.blocks.keys()
                or not self.source.keys() <= self.blocks.keys() | self.deleted.keys()):
            raise ConflictError("工作区未完整覆盖原文")
        for removed, kept in self.deleted.items():
            if kept is not None and self.blocks.get(kept) != self.source[removed]:
                raise ConflictError("重复内容的保留块已删除或修改")
        groups: dict[str, tuple[str, list[tuple[str, str]]]] = {}
        for key, point in self.points.items():
            if not point.blocks and not point.heading:
                if key == "p1":
                    continue
                raise ConflictError("有未填充的知识点")
            if point.title in DEFAULT_POINT_TITLES:
                raise ConflictError("仍有未命名的知识点")
            category = self._category(point.category)
            body = self._point_body(point)
            groups.setdefault(category.lower(), (category, []))[1].append((point.title, body))
        if pending := groups.pop(PENDING_CATEGORY, None):
            groups[PENDING_CATEGORY] = pending
        sections, expected = [], []
        for category, points in groups.values():
            sections.append(_heading(1, category))
            for title, body in points:
                sections.append(_heading(2, title))
                if body:
                    sections.append(body)
            expected.append((category, [(title, body or title) for title, body in points]))
        draft = "\n\n".join(sections) + "\n"
        parsed = parse_draft_markdown(draft)
        actual = [(c.title, [(p.title, p.content) for p in c.knowledge_points]) for c in parsed.categories]
        if actual != expected:
            raise ConflictError("整理后的草稿无法按知识点分段")
        return draft
