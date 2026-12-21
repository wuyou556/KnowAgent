from langgraph.graph import MessagesState

from app.workflows.knowledge_import.schemas.common import KnowledgeImportInput

class KnowledgeImportState(MessagesState):
    input: dict | KnowledgeImportInput
    source_metadata: dict | None
    markdown_content: str | None
    parsed_content: dict | None
    comparison_categories: dict[str, str] | None
    comparison_deadline: float
    review_items: list[dict] | None
    draft: dict | None
    status: str
    revision: int
    error: str | None
    feedback: dict | None
    resume_existing: bool
