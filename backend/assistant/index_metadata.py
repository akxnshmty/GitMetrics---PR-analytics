"""Metadata checks shared by the assistant indexer and retriever."""

import psycopg2
from sqlalchemy.engine import make_url

from backend.assistant.config import DATABASE_URL, EMBEDDING_DIM, EMBEDDING_MODEL


INDEX_NAME = "assistant_chunks"
METADATA_TABLE_NAME = "public.assistant_index_metadata"


def _connection():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is required to validate the assistant index.")
    url = make_url(DATABASE_URL)
    return psycopg2.connect(
        url.set(drivername="postgresql").render_as_string(hide_password=False)
    )


def vector_store_connection_urls():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is required to configure the assistant vector store.")
    url = make_url(DATABASE_URL)
    return (
        url.set(drivername="postgresql+psycopg2"),
        url.set(drivername="postgresql+asyncpg"),
    )


def ensure_metadata_table() -> None:
    with _connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {METADATA_TABLE_NAME} (
                    index_name TEXT PRIMARY KEY,
                    embedding_model TEXT NOT NULL,
                    embedding_dim INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )


def validate_index_metadata(require_ready: bool = True):
    if not EMBEDDING_MODEL or EMBEDDING_DIM is None:
        raise RuntimeError("EMBEDDING_MODEL and EMBEDDING_DIM are required.")
    try:
        with _connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"""
                    SELECT embedding_model, embedding_dim, status
                    FROM {METADATA_TABLE_NAME}
                    WHERE index_name = %s;
                    """,
                    (INDEX_NAME,),
                )
                row = cursor.fetchone()
    except psycopg2.errors.UndefinedTable as error:
        raise RuntimeError("Assistant index metadata is missing; build the index.") from error
    except psycopg2.Error as error:
        raise RuntimeError("Could not verify assistant index metadata.") from error

    if row is None:
        raise RuntimeError("Assistant index metadata is missing; build the index.")
    model, dimension, status = row
    if model != EMBEDDING_MODEL or dimension != EMBEDDING_DIM:
        raise RuntimeError(
            "Assistant index embedding configuration mismatch: "
            f"stored model/dimension={model}/{dimension}, "
            f"configured model/dimension={EMBEDDING_MODEL}/{EMBEDDING_DIM}."
        )
    if require_ready and status != "ready":
        raise RuntimeError(f"Assistant index is not ready (status={status}).")
    return model, dimension, status


def record_index_status(status: str, chunk_count: int = 0) -> None:
    if not EMBEDDING_MODEL or EMBEDDING_DIM is None:
        raise RuntimeError("EMBEDDING_MODEL and EMBEDDING_DIM are required.")
    with _connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                INSERT INTO {METADATA_TABLE_NAME}
                    (index_name, embedding_model, embedding_dim, status, chunk_count, updated_at)
                VALUES (%s, %s, %s, %s, %s, NOW())
                ON CONFLICT (index_name) DO UPDATE SET
                    embedding_model = EXCLUDED.embedding_model,
                    embedding_dim = EXCLUDED.embedding_dim,
                    status = EXCLUDED.status,
                    chunk_count = EXCLUDED.chunk_count,
                    updated_at = NOW();
                """,
                (INDEX_NAME, EMBEDDING_MODEL, EMBEDDING_DIM, status, chunk_count),
            )
