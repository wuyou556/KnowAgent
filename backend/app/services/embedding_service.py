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
        children_map: dict[str, list[str]] = {}
        for row in rows:
            if "\\" in row.full_title:
                parent = row.full_title.rsplit("\\", 1)[0]
                children_map.setdefault(parent, []).append(row.title)

        results = []
        for row in rows:
            if row.level == 3:
                content = (row.content or "内容为空或缺失").strip()
                text = f"{row.title}：{content}"
            else:
                child_titles = children_map.get(row.full_title, [])
                if child_titles:
                    text = f"{row.full_title}包含知识点有：{', '.join(child_titles)}"
                else:
                    content = (row.content or "内容为空或缺失").strip()
                    text = f"{row.title}：{content}"

            if not text.strip():
                text = (row.title or "").strip() or "空知识点"

            results.append({
                "id": row.id,
                "text": text,
                "metadata": {
                    "title": row.title,
                    "full_title": row.full_title,
                    "level": row.level,
                },
            })

        return results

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
            if None in vectors:
                raise ValueError(f"Embedding API 返回数据不完整，缺失索引: {[i for i, v in enumerate(vectors) if v is None]}")

            embeddings.extend(vectors)
        return embeddings