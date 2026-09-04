"""Local text embeddings via fastembed (ONNX, no GPU/torch required).

Kept as a thin wrapper so the rest of the app depends on a stable interface
rather than the fastembed API directly.
"""

import asyncio
from functools import lru_cache

from app.config import get_settings


@lru_cache
def _get_model():
    from fastembed import TextEmbedding

    settings = get_settings()
    return TextEmbedding(model_name=settings.embedding_model)


async def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _embed_sync, texts)


def _embed_sync(texts: list[str]) -> list[list[float]]:
    model = _get_model()
    return [vec.tolist() for vec in model.embed(texts)]


async def embed_query(text: str) -> list[float]:
    vectors = await embed_texts([text])
    return vectors[0]
