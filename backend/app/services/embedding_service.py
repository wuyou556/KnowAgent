from app.config import get_settings
from openai import AsyncOpenAI


class EmbeddingsService:
    def __init__(self):
        self.settings = get_settings()
        self.client = AsyncOpenAI(
            api_key=self.settings.QWEN_API_KEY,
            base_url=self.settings.QWEN_BASE_URL,
        )

    @staticmethod
    def build_embedding_texts(rows: list) -> list[dict]:
        """Build the exact input for each (chunk, knowledge point) pair."""
        from app.services.chunk_service import embedding_text

        return [
            {
                "id": chunk.id,
                "text": embedding_text(point.full_title, chunk.chapter_path, chunk.content),
                "metadata": {
                    "knowledge_point_id": point.id,
                    "chapter_key": chunk.chapter_key,
                    "chapter_path": chunk.chapter_path,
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