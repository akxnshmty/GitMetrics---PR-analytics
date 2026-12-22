"""OpenAI-compatible clients configured for OpenRouter."""

from typing import List, Sequence

from openai import AsyncOpenAI, OpenAI

from backend.assistant.config import (
    EMBEDDING_API_KEY,
    EMBEDDING_BASE_URL,
    EMBEDDING_DIM,
    EMBEDDING_MODEL,
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MODEL,
)


def create_chat_client() -> AsyncOpenAI:
    if not LLM_API_KEY:
        raise RuntimeError("LLM_API_KEY is required for chat.")
    if not LLM_MODEL:
        raise RuntimeError("LLM_MODEL is required for chat.")
    return AsyncOpenAI(api_key=LLM_API_KEY, base_url=LLM_BASE_URL)


def create_embedding_client() -> OpenAI:
    if not EMBEDDING_API_KEY:
        raise RuntimeError("EMBEDDING_API_KEY or LLM_API_KEY is required for embeddings.")
    if not EMBEDDING_MODEL:
        raise RuntimeError("EMBEDDING_MODEL is required for embeddings.")
    if EMBEDDING_DIM is None:
        raise RuntimeError("EMBEDDING_DIM is required for embeddings.")
    return OpenAI(api_key=EMBEDDING_API_KEY, base_url=EMBEDDING_BASE_URL)


def embed_texts(texts: Sequence[str]) -> List[List[float]]:
    if not texts:
        return []

    response = create_embedding_client().embeddings.create(
        model=EMBEDDING_MODEL,
        input=list(texts),
    )
    vectors = [item.embedding for item in response.data]
    if len(vectors) != len(texts):
        raise RuntimeError(
            f"Embedding service returned {len(vectors)} vectors for {len(texts)} inputs."
        )

    for vector in vectors:
        if len(vector) != EMBEDDING_DIM:
            raise RuntimeError(
                f"Embedding dimension mismatch: configured {EMBEDDING_DIM}, "
                f"received {len(vector)}."
            )
    return vectors


def embed_text(text: str) -> List[float]:
    vectors = embed_texts([text])
    return vectors[0]
