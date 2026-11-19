"""Parse source documents into an editable, uncommitted knowledge draft."""
import json
from pydantic import ValidationError as PydanticValidationError
from langchain_core.exceptions import OutputParserException
from sqlalchemy import select
from app.utils.llm_parser import KnowledgeParser, Classifications
from app.utils.document_splitter import split_h2_document, UnsafeMarkdown
from app.models.knowledge import KnowledgeSource, KnowledgePoint
from app.services.knowledge_service import LocalFileStorage
from app.crud.task import save_parsed_result
from app.config import get_settings
from app.exceptions import KnowAgentError, LLMError, LLMOutputError, ValidationError
from app.schemas.knowledge_parse import ParsedKnowledge, CategoryDraft, KnowledgePointDraft

MAX_HEADINGS = 200
MAX_CATEGORIES = 200
MAX_PROMPT_BYTES = 32 * 1024
MAX_FALLBACK_BYTES = 64 * 1024


def normalized(title):
    return title.strip().lower()


def check_categories(categories, candidates):
    by_id = {str(c['id']): c for c in candidates}
    by_name = {normalized(c['title']): c for c in candidates}
    seen = set()
    for cat in categories:
        key = normalized(cat.title)
        if cat.category_id is not None:
            existing = by_id.get(str(cat.category_id))
            if existing is None or normalized(existing['title']) != key:
                raise LLMOutputError('模型返回不存在或名称不匹配的分类')
            key = str(cat.category_id)
        else:
            if key in by_name:
                raise LLMOutputError('模型建议新建的分类已存在')
            key = 'new:' + key
        if key in seen or not cat.knowledge_points:
            raise LLMOutputError('模型返回重复或空分类')
        seen.add(key)


class ParseService:
    def __init__(self, db, parser=None, storage=None):
        self.db = db
        self.parser = parser or KnowledgeParser()
        self.storage = storage or LocalFileStorage(get_settings().UPLOAD_DIR)

    async def _fallback(self, text, candidates, reason):
        if len(text.encode('utf-8')) > MAX_FALLBACK_BYTES:
            raise ValidationError('全文兜底正文超过 64 KiB 上限')
        try:
            parsed = await self.parser.parse_markdown(text, candidates)
            parsed = ParsedKnowledge.model_validate(parsed)
            if not parsed.categories:
                raise LLMOutputError('兜底解析结果为空')
            check_categories(parsed.categories, candidates)
        except KnowAgentError:
            raise
        except (PydanticValidationError, OutputParserException, json.JSONDecodeError) as exc:
            raise LLMOutputError('兜底 LLM 返回结构不符合要求') from exc
        except Exception as exc:
            raise LLMError('兜底 LLM 调用失败') from exc
        return parsed, 'full_text_fallback', reason

    async def parse(self, source: KnowledgeSource) -> None:
        raw = await self.storage.read(source.object_key)
        try:
            text = raw.decode('utf-8')
        except UnicodeDecodeError as exc:
            raise ValidationError(f'{source.name} 解码失败，请检查源文件编码是否为 utf-8 格式') from exc
        rows = self.db.execute(select(KnowledgePoint.id, KnowledgePoint.title)
                               .where(KnowledgePoint.node_type == 'category')
                               .order_by(KnowledgePoint.title, KnowledgePoint.id)).all()
        candidates = [{'id': str(row.id), 'title': row.title} for row in rows]
        if len(candidates) > MAX_CATEGORIES:
            raise ValidationError('已有分类超过 200 个上限')
        try:
            headings = split_h2_document(text)
        except UnsafeMarkdown as exc:
            parsed, method, reason = await self._fallback(text, candidates, str(exc))
        else:
            if len(headings) > MAX_HEADINGS:
                raise ValidationError('H2 标题超过 200 个上限')
            payload = {'filename': source.name, 'headings': [
                {k: h[k] for k in ('heading_id', 'level', 'title', 'path', 'order')} for h in headings],
                'categories': candidates}
            if len(json.dumps(payload, ensure_ascii=False).encode('utf-8')) > MAX_PROMPT_BYTES:
                raise ValidationError('分类数据超过 32 KiB 上限')
            try:
                result = Classifications.model_validate(await self.parser.classify_headings(payload))
                expected = {h['heading_id'] for h in headings}
                ids = [a.heading_id for a in result.assignments]
                if len(ids) != len(expected) or set(ids) != expected:
                    raise LLMOutputError('模型未对每个 H2 恰好分类一次')
                by_id = {c['id']: c for c in candidates}
                assignments = {a.heading_id: a for a in result.assignments}
                groups = {}
                for heading in headings:
                    a = assignments[heading['heading_id']]
                    if (a.category_id is None) == (a.new_category is None):
                        raise LLMOutputError('模型分类目标必须是已有或新分类之一')
                    if a.category_id is not None:
                        existing = by_id.get(str(a.category_id))
                        if existing is None:
                            raise LLMOutputError('模型返回未知分类 ID')
                        key, title = str(a.category_id), existing['title']
                    else:
                        title = a.new_category.strip()
                        if not title or len(title) > 200:
                            raise LLMOutputError('模型返回非法分类名称')
                        key = 'new:' + normalized(title)
                    if key not in groups:
                        groups[key] = CategoryDraft(category_id=a.category_id, title=title, knowledge_points=[])
                    groups[key].knowledge_points.append(KnowledgePointDraft(title=heading['title'], content=heading['content']))
                parsed = ParsedKnowledge(categories=list(groups.values()))
                check_categories(parsed.categories, candidates)
                method, reason = 'heading_classification', None
            except (PydanticValidationError, OutputParserException, LLMOutputError, ValueError) as exc:
                parsed, method, reason = await self._fallback(text, candidates, f'分类结果无效: {exc}')
            except KnowAgentError:
                raise
            except Exception as exc:
                raise LLMError(f'分类 LLM 调用失败: {source.name}') from exc
        draft = parsed.model_dump(mode='json')
        draft.update(parse_method=method, fallback_reason=reason)
        save_parsed_result(self.db, source.id, draft)
