from sqlalchemy.orm import Session
from sqlalchemy import func, select

from app.models.knowledge import KnowledgeSource

def get_source_list(db: Session) -> list[KnowledgeSource]:
    stmt = select(KnowledgeSource).order_by(KnowledgeSource.created_at)
    sources = db.execute(stmt).scalars().all()
    return sources


def get_source_page(db: Session, page: int, page_size: int) -> tuple[list, int]:
    """上传记录分页，所有状态都查，最新在前。

    只 select 列表需要的列，不加载 parsed_result（JSONB 草稿可达几十 KB）。
    created_at 相同时按 id 兜底排序，保证翻页不重不漏。
    """
    total = db.execute(select(func.count()).select_from(KnowledgeSource)).scalar_one()
    stmt = (
        select(
            KnowledgeSource.id,
            KnowledgeSource.name,
            KnowledgeSource.parse_status,
            KnowledgeSource.created_at,
        )
        .order_by(KnowledgeSource.created_at.desc(), KnowledgeSource.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = db.execute(stmt).all()
    return rows, total
