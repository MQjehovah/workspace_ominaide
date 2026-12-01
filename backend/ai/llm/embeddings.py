from openai import AsyncOpenAI
from core.config.settings import settings
from ai.llm.clients import get_openai_client

_embedding_client: AsyncOpenAI | None = None


def get_embedding_client() -> AsyncOpenAI | None:
    global _embedding_client
    if _embedding_client is None:
        key = settings.embedding_api_key or settings.llm_api_key
        base = settings.embedding_base_url
        if key:
            _embedding_client = get_openai_client(base, key)
    return _embedding_client


async def generate_embedding(text: str, model: str | None = None) -> list[float] | None:
    client = get_embedding_client()
    if not client:
        return None

    text = text[:8000]
    if not text.strip():
        return None

    model = model or settings.embedding_model
    try:
        resp = await client.embeddings.create(model=model, input=text)
        return resp.data[0].embedding
    except Exception:
        return None


async def generate_embedding_batch(texts: list[str], model: str | None = None) -> list[list[float] | None]:
    """Embed many texts in small batches.

    Sending every chunk of a long note in one request made providers reject the
    batch (too many inputs / too many tokens), which silently left large notes
    without vectors. Batch, truncate, and fall back to single inputs.
    """
    client = get_embedding_client()
    if not client:
        return [None] * len(texts)
    model = model or settings.embedding_model

    inputs = [(t or "")[:2000] for t in texts]
    results: list[list[float] | None] = [None] * len(inputs)
    batch_size = 16

    for start in range(0, len(inputs), batch_size):
        part = inputs[start:start + batch_size]
        indexes = [i for i, text in enumerate(part) if text.strip()]
        if not indexes:
            continue
        batch = [part[i] for i in indexes]
        try:
            resp = await client.embeddings.create(model=model, input=batch)
            for data in resp.data:
                if 0 <= data.index < len(indexes):
                    results[start + indexes[data.index]] = data.embedding
            continue
        except Exception:
            pass
        # Provider rejected the batch: retry one by one so one bad chunk does
        # not drop the whole note.
        for i in indexes:
            try:
                resp = await client.embeddings.create(model=model, input=part[i])
                results[start + i] = resp.data[0].embedding
            except Exception:
                results[start + i] = None
    return results
