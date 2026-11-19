"""Split Markdown into internal chunks and enqueue vector generation."""
import hashlib
from functools import lru_cache

import tiktoken
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models.knowledge import KnowledgeChunk, KnowledgePoint
from app.utils.markdown import extract_markdown_sections

MAX_CHUNK_TOKENS = 512
CHUNK_OVERLAP_TOKENS = 64


@lru_cache(maxsize=1)
def tokenizer():
    return tiktoken.get_encoding("cl100k_base")


def embedding_text(full_title: str, chapter_path: list[str], content: str) -> str:
    chapter = " > ".join(chapter_path)
    return f"{full_title}\n\n章节：{chapter}\n\n{content}" if chapter else f"{full_title}\n\n{content}"


def _decode(tokens: list[int]) -> str | None:
    try:
        return b"".join(tokenizer().decode_single_token_bytes(token) for token in tokens).decode("utf-8")
    except UnicodeDecodeError:
        return None


def split_section(text: str, full_title: str, chapter_path: list[str]) -> list[tuple[str, int]]:
    """Split on valid UTF-8/token boundaries; include prefix in the 512-token budget."""
    enc = tokenizer()
    tokens = enc.encode(text, disallowed_special=())
    if not tokens:
        return []
    parts = []
    start = 0
    overlap = 0
    while start < len(tokens):
        best = None
        candidates = []
        for end in range(start + 1, min(len(tokens), start + MAX_CHUNK_TOKENS) + 1):
            part = _decode(tokens[start:end])
            if part is None or enc.encode(part, disallowed_special=()) != tokens[start:end]:
                continue
            if len(enc.encode(embedding_text(full_title, chapter_path, part), disallowed_special=())) > MAX_CHUNK_TOKENS:
                continue
            if end < len(tokens):
                next_start = end - CHUNK_OVERLAP_TOKENS
                if next_start <= start:
                    continue
                repeated = _decode(tokens[next_start:end])
                if repeated is None or enc.encode(repeated, disallowed_special=()) != tokens[next_start:end]:
                    continue
            best = end
            if part.endswith(("\n\n", "\n", "。", "！", "？", ". ", "! ", "? ")):
                candidates.append(end)
        if best is None:
            raise ValueError("标题路径或文本无法在 512 Token 限制下按 64 Token 重叠切分")
        if best < len(tokens):
            # Prefer a semantic boundary near the maximum rather than a tiny chunk.
            nearby = [end for end in candidates if end >= start + (best - start) * 3 // 4]
            if nearby:
                best = nearby[-1]
        part = _decode(tokens[start:best])
        assert part is not None
        parts.append((part, overlap))
        if best == len(tokens):
            break
        start = best - CHUNK_OVERLAP_TOKENS
        overlap = CHUNK_OVERLAP_TOKENS
    return parts


def rebuild_knowledge_point_chunks(db: Session, knowledge_point_id) -> list[KnowledgeChunk]:
    """Replace a point's chunks in the caller's transaction, without committing."""
    point = db.get(KnowledgePoint, knowledge_point_id)
    if point is None or point.node_type != "knowledge_point":
        raise ValueError("知识点不存在")
    specs = []
    for section in extract_markdown_sections(point.content or ""):
        pieces = split_section(section["markdown"], point.full_title, section["path"])
        for index, (content, overlap) in enumerate(pieces):
            specs.append(KnowledgeChunk(
                knowledge_point_id=point.id,
                chapter_key=section["chapter_key"],
                chapter_title=section["title"],
                chapter_path=section["path"],
                chunk_index=index,
                chunk_count=len(pieces),
                content=content,
                token_count=len(tokenizer().encode(content, disallowed_special=())),
                overlap_tokens=overlap,
                content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            ))
    db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.knowledge_point_id == point.id))
    db.flush()
    for chunk in specs:
        db.add(chunk)
        db.flush()
    return specs
