import math
from asyncio import timeout
from datetime import datetime, timezone

from openai import AsyncOpenAI

from app.config.models import get_embedding_settings
from app.models.knowledge import KnowledgeChunk, KnowledgePoint


class EmbeddingsService:
    def __init__(self):
        self.settings = get_embedding_settings()
        self.client = AsyncOpenAI(
            api_key=self.settings.QWEN_API_KEY,
            base_url=self.settings.QWEN_BASE_URL,
        )

    @staticmethod
    def build_embedding_texts(rows: list[tuple[KnowledgeChunk, KnowledgePoint]]) -> list[dict]:
        """按分块和所属知识点构造向量化输入。"""
        from app.services.chunk_service import embedding_text

        return [
            {
                "id": chunk.id,
                "text": embedding_text(point.full_title, chunk.chapter_title, chunk.content),
                "metadata": {
                    "knowledge_point_id": point.id,
                    "chapter_title": chunk.chapter_title,
                    "chunk_index": chunk.chunk_index,
                },
            }
            for chunk, point in rows
        ]

    async def embedding(self, text: str) -> list[float]:
        completion = await self.client.embeddings.create(
            model=self.settings.QWEN_EMBEDDING_MODEL,
            input=text,
            dimensions=1024,
            encoding_format="float",
        )
        return completion.data[0].embedding

    async def embeddings_batch(self, texts: list[str]) -> list[list[float]]:
        embeddings: list[list[float]] = []
        for i in range(0, len(texts), 10):
            chunk = texts[i : i + 10]
            completion = await self.client.embeddings.create(
                model=self.settings.QWEN_EMBEDDING_MODEL,
                input=chunk,
                dimensions=1024,
                encoding_format="float",
            )
            vectors = [None] * len(chunk)
            for item in completion.data:
                vectors[item.index] = item.embedding

            # 检查是否有缺失的索引（API 返回不完整）
            if any(vector is None for vector in vectors):
                raise ValueError(f"Embedding API 返回数据不完整，缺失索引: {[i for i, v in enumerate(vectors) if v is None]}")

            embeddings.extend(vectors)
        return embeddings

    async def embed_chunks(self, rows: list[tuple[KnowledgeChunk, KnowledgePoint]]) -> None:
        """向量化本次导入的分块，由调用方提交或回滚。"""
        payloads = self.build_embedding_texts(rows)
        async with timeout(self.settings.QWEN_EMBEDDING_TIMEOUT_SECONDS):
            vectors = await self.embeddings_batch([payload["text"] for payload in payloads])
        self._validate_batch(vectors, len(rows))

        completed_at = datetime.now(timezone.utc)
        for (chunk, _), vector in zip(rows, vectors, strict=True):
            chunk.embedding = vector
            chunk.embedding_model = self.settings.QWEN_EMBEDDING_MODEL
            chunk.embedding_status = "completed"
            chunk.embedding_completed_at = completed_at

    async def embed_query(self, query: str) -> list[float]:
        """将单条用户检索问题转换为向量。"""
        vectors = await self.embed_queries([query])
        return vectors[0]


    async def embed_queries(
        self,
        queries: list[str],
    ) -> list[list[float]]:
        """将多条用户检索问题批量转换为向量。"""
        if not queries:
            raise ValueError("检索 Query 列表不能为空")

        vectors = await self.embeddings_batch(queries)

        self._validate_batch(vectors, len(queries))
        return vectors

    @classmethod
    def _validate_batch(cls, vectors: list[list[float]], expected: int) -> None:
        if len(vectors) != expected:
            raise ValueError("Embedding API 返回的向量数量不一致")
        for vector in vectors:
            cls._validate_embedding(vector)

    @staticmethod
    def _validate_embedding(vector: list[float]) -> None:
        """检查向量维度及数值，避免无效向量进入数据库检索。"""
        if len(vector) != 1024:
            raise ValueError("Embedding 向量维度必须为 1024")
        if any(not math.isfinite(value) for value in vector):
            raise ValueError("Embedding 向量包含无效数值")
