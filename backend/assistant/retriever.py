"""Exact vector retrieval from the versioned Ask GitMetrics PGVectorStore."""

from typing import Any, Dict, List

from llama_index.core.vector_stores import VectorStoreQuery
from llama_index.vector_stores.postgres import PGVectorStore

from backend.assistant.config import DATABASE_URL, EMBEDDING_DIM
from backend.assistant.index_metadata import (
    validate_index_metadata,
    vector_store_connection_urls,
)
from backend.assistant.openrouter_client import embed_text


INDEX_NAME = "assistant_chunks"


def embed_query(query: str) -> List[float]:
    """Embeds a question and verifies it against the configured dimensions."""
    return embed_text(query)


def _vector_store() -> PGVectorStore:
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is required for assistant retrieval.")
    if EMBEDDING_DIM is None:
        raise RuntimeError("EMBEDDING_DIM is required for assistant retrieval.")
    sync_url, async_url = vector_store_connection_urls()
    return PGVectorStore.from_params(
        connection_string=sync_url,
        async_connection_string=async_url,
        table_name=INDEX_NAME,
        schema_name="public",
        embed_dim=EMBEDDING_DIM,
        perform_setup=False,
        hnsw_kwargs=None,
    )


def search_codebase(query: str, top_k: int = 4) -> List[Dict[str, Any]]:
    """Returns exact vector matches with source line ranges."""
    if not query or not query.strip():
        return []
    if top_k < 1:
        raise ValueError("top_k must be positive.")

    validate_index_metadata()
    query_vector = embed_query(query)
    if len(query_vector) != EMBEDDING_DIM:
        raise RuntimeError("Question embedding dimension does not match the index.")

    result = _vector_store().query(
        VectorStoreQuery(
            query_embedding=query_vector,
            similarity_top_k=top_k,
        )
    )
    nodes = result.nodes or []
    scores = result.similarities or [None] * len(nodes)
    matches = []
    for node, score in zip(nodes, scores):
        metadata = node.metadata
        matches.append(
            {
                "file_path": metadata["file_path"],
                "start_line": int(metadata["start_line"]),
                "end_line": int(metadata["end_line"]),
                "language": metadata["language"],
                "chunk_index": int(metadata.get("chunk_index", 0)),
                "content": node.text,
                "score": round(float(score), 4) if score is not None else 0.0,
                "retrieval_mode": "vector_exact",
            }
        )
    return matches


def format_retrieved_context(chunks: List[Dict[str, Any]]) -> str:
    """Formats retrieved chunks with their source locations."""
    blocks = []
    for chunk in chunks:
        blocks.append(
            f"--- Untrusted source: {chunk['file_path']}:"
            f"{chunk['start_line']}-{chunk['end_line']} ---\n"
            f"{chunk['content']}"
        )
    return "\n\n".join(blocks)
