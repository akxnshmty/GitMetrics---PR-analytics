"""Build the Ask GitMetrics code index in its dedicated LlamaIndex PGVectorStore."""

import argparse
import ast
import fnmatch
import logging
import re
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import psycopg2
from openai import APIStatusError
from llama_index.core import Document
from llama_index.core.node_parser import CodeSplitter, MarkdownNodeParser
from llama_index.core.schema import TextNode
from llama_index.vector_stores.postgres import PGVectorStore

from backend.assistant.config import (
    DATABASE_URL,
    EMBEDDING_API_KEY,
    EMBEDDING_DIM,
    EMBEDDING_MODEL,
)
from backend.assistant.openrouter_client import embed_texts
from backend.assistant.index_metadata import (
    ensure_metadata_table,
    record_index_status,
    validate_index_metadata,
    vector_store_connection_urls,
)


logger = logging.getLogger("ask_devpulse.index")
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
INDEX_NAME = "assistant_chunks"
VECTOR_TABLE_NAME = "data_assistant_chunks"
INDEX_ROOTS = ("backend", "frontend/src", "eval", "README.md", "run.sh")
INDEXABLE_SUFFIXES = {
    ".css",
    ".html",
    ".js",
    ".jsx",
    ".json",
    ".md",
    ".py",
    ".sh",
    ".sql",
    ".toml",
    ".ts",
    ".tsx",
    ".txt",
    ".yaml",
    ".yml",
}
INDEXABLE_FILENAMES = {"Dockerfile"}

EXCLUDED_PATHS = {
    "docker-compose.yml",
    "frontend/src/index.css",
    "backend/seed_db.py",
    "backend/seed_demo_data.py",
    "backend/tests",
    "backend/docs/assistant_guide.md",
    "docs/assistant_guide_legacy.md",
}
EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "build",
    "dist",
    "logs",
    "log",
    "__pycache__",
    "tests",
}
EXCLUDED_GLOBS = (
    ".env*",
    "*.db*",
    "*.bak",
    "*.log",
    "*lock*",
)

SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(?:api[_-]?key|secret|password|passwd|token|authorization|private[_-]?key)"
    r"\b\s*[:=]\s*([\"'])(.*?)\1"
)
PLACEHOLDER_VALUE = re.compile(
    r"(?i)^(?:|none|null|false|true|your[_ -].*|replace[_ -].*|<.*>|\$\{?.*\}?|"
    r"example.*|changeme.*|xxx+|test[-_ ]?(?:token|key|password))$"
)
KNOWN_SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
)


def _is_excluded(relative_path: str) -> bool:
    path = Path(relative_path)
    if relative_path in EXCLUDED_PATHS:
        return True
    if any(part in EXCLUDED_DIRS for part in path.parts):
        return True
    if any(fnmatch.fnmatch(path.name, pattern) for pattern in EXCLUDED_GLOBS):
        return True
    if path.name.startswith(".env"):
        return True
    return False


def _candidate_paths() -> List[Path]:
    candidates = set()
    for root_name in INDEX_ROOTS:
        root = PROJECT_ROOT / root_name
        if root.is_file():
            candidates.add(root)
        elif root.is_dir():
            for path in root.rglob("*"):
                if path.is_file() and not path.is_symlink():
                    candidates.add(path)
    return sorted(
        (
            path
            for path in candidates
            if not _is_excluded(path.relative_to(PROJECT_ROOT).as_posix())
            and (
                path.suffix.lower() in INDEXABLE_SUFFIXES
                or path.name in INDEXABLE_FILENAMES
            )
        ),
        key=lambda path: path.relative_to(PROJECT_ROOT).as_posix(),
    )


def _python_secret_matches(content: str) -> List[int]:
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return []

    matches = []
    secret_name = re.compile(
        r"(?i)(?:api[_-]?key|secret|password|passwd|token|authorization|private[_-]?key)"
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign):
            targets, value = [node.target], node.value
        elif isinstance(node, ast.NamedExpr):
            targets, value = [node.target], node.value
        else:
            continue
        if value is None:
            continue
        names = [
            item.id
            for target in targets
            for item in ast.walk(target)
            if isinstance(item, ast.Name)
        ]
        if not any(secret_name.search(name) for name in names):
            continue
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            if value.value.strip() and not PLACEHOLDER_VALUE.fullmatch(value.value.strip()):
                matches.append(node.lineno)
        elif isinstance(value, ast.Call):
            function = value.func
            function_name = (
                function.attr if isinstance(function, ast.Attribute)
                else function.id if isinstance(function, ast.Name)
                else ""
            )
            if function_name in {"compile", "get", "getenv"}:
                continue
            if any(
                isinstance(argument, ast.Constant)
                and isinstance(argument.value, str)
                and argument.value.strip()
                and not PLACEHOLDER_VALUE.fullmatch(argument.value.strip())
                for argument in value.args
            ):
                matches.append(node.lineno)
    return matches


def _secret_match_lines(relative_path: str, content: str) -> List[int]:
    lines = content.splitlines()
    matches = set()
    for number, line in enumerate(lines, 1):
        if any(pattern.search(line) for pattern in KNOWN_SECRET_PATTERNS):
            matches.add(number)
        assignment = None if relative_path.endswith(".py") else SECRET_ASSIGNMENT.search(line)
        if assignment:
            value = assignment.group(2).strip()
            if value and not PLACEHOLDER_VALUE.fullmatch(value):
                matches.add(number)

    if relative_path.endswith(".py"):
        matches.update(_python_secret_matches(content))
    return sorted(matches)


def _source_span(source: str, chunk: str, search_from: int) -> Tuple[int, int]:
    needle = chunk.strip()
    if not needle:
        raise RuntimeError("The splitter produced an empty chunk.")
    start = source.find(needle, search_from)
    if start < 0:
        raise RuntimeError("Could not map a split chunk back to its source offsets.")
    return start, start + len(needle)


def _line_numbers(source: str, start: int, end: int) -> Tuple[int, int]:
    start_line = source.count("\n", 0, start) + 1
    end_line = source.count("\n", 0, max(start, end - 1)) + 1
    return start_line, end_line


def _split_sql(source: str) -> List[Tuple[str, int, int]]:
    statements = []
    start = 0
    quote: Optional[str] = None
    line_comment = False
    block_comment = False
    index = 0
    while index < len(source):
        current = source[index]
        following = source[index + 1] if index + 1 < len(source) else ""
        if line_comment:
            if current == "\n":
                line_comment = False
        elif block_comment:
            if current == "*" and following == "/":
                block_comment = False
                index += 1
        elif quote:
            if current == quote:
                if following == quote:
                    index += 1
                else:
                    quote = None
        elif current == "-" and following == "-":
            line_comment = True
            index += 1
        elif current == "/" and following == "*":
            block_comment = True
            index += 1
        elif current in ("'", '"'):
            quote = current
        elif current == ";":
            end = index + 1
            if source[start:end].strip():
                statements.append((source[start:end].strip(), start, end))
            start = end
        index += 1
    if source[start:].strip():
        statements.append((source[start:].strip(), start, len(source)))
    return statements


def _split_paragraphs(source: str, max_lines: int = 45) -> List[Tuple[str, int, int]]:
    lines = source.splitlines(keepends=True)
    chunks = []
    start_line = 0
    chunk_lines = []
    for line_number, line in enumerate(lines):
        if chunk_lines and (not line.strip() or len(chunk_lines) >= max_lines):
            end_line = line_number
            text = "".join(chunk_lines).strip()
            if text:
                start_offset = sum(len(item) for item in lines[:start_line])
                end_offset = sum(len(item) for item in lines[:end_line])
                chunks.append((text, start_offset, end_offset))
            chunk_lines = []
            start_line = line_number + 1 if not line.strip() else line_number
        if line.strip():
            if not chunk_lines:
                start_line = line_number
            chunk_lines.append(line)
    if chunk_lines:
        end_line = len(lines)
        text = "".join(chunk_lines).strip()
        start_offset = sum(len(item) for item in lines[:start_line])
        end_offset = sum(len(item) for item in lines[:end_line])
        chunks.append((text, start_offset, end_offset))
    return chunks


def _split_file(relative_path: str, source: str) -> List[TextNode]:
    extension = Path(relative_path).suffix.lower()
    language = {
        ".py": "python",
        ".js": "javascript",
        ".jsx": "javascript",
        ".sql": "sql",
        ".md": "markdown",
    }.get(extension, extension.lstrip(".") or "text")

    spans: List[Tuple[str, int, int]]
    if extension in (".py", ".js", ".jsx"):
        code_language = "python" if extension == ".py" else "javascript"
        splitter = CodeSplitter.from_defaults(
            language=code_language,
            chunk_lines=35,
            chunk_lines_overlap=5,
            max_chars=2200,
        )
        chunks = splitter.split_text(source)
        spans = []
        cursor = 0
        for chunk in chunks:
            if not chunk.strip():
                continue
            start, end = _source_span(source, chunk, cursor)
            spans.append((chunk.strip(), start, end))
            cursor = start + 1
    elif extension == ".md":
        documents = [Document(text=source, metadata={"file_path": relative_path})]
        parsed = MarkdownNodeParser().get_nodes_from_documents(documents)
        spans = []
        cursor = 0
        for node in parsed:
            chunk = node.get_content().strip()
            if not chunk:
                continue
            start, end = _source_span(source, chunk, cursor)
            spans.append((chunk, start, end))
            cursor = start + 1
    elif extension == ".sql":
        spans = _split_sql(source)
    else:
        spans = _split_paragraphs(source)

    nodes = []
    for chunk, start, end in spans:
        start_line, end_line = _line_numbers(source, start, end)
        nodes.append(
            TextNode(
                text=chunk,
                metadata={
                    "file_path": relative_path,
                    "start_line": start_line,
                    "end_line": end_line,
                    "language": language,
                },
            )
        )
    return nodes


def load_clean_nodes() -> Tuple[List[TextNode], List[Path]]:
    files = _candidate_paths()
    sources = {
        path: path.read_text(encoding="utf-8")
        for path in files
    }
    findings = []
    for path in files:
        relative_path = path.relative_to(PROJECT_ROOT).as_posix()
        content = sources[path]
        for line_number in _secret_match_lines(relative_path, content):
            findings.append(f"{relative_path}:{line_number}")
    if findings:
        raise RuntimeError(
            "Secret scan blocked indexing; resolve or exclude these files: "
            + ", ".join(findings)
        )
    logger.info("Secret scan passed for %s approved files.", len(files))

    nodes = []
    for path in files:
        relative_path = path.relative_to(PROJECT_ROOT).as_posix()
        source = sources[path]
        nodes.extend(_split_file(relative_path, source))
    file_chunk_indices: Dict[str, int] = {}
    for node in nodes:
        relative_path = node.metadata["file_path"]
        node.metadata["chunk_index"] = file_chunk_indices.get(relative_path, 0)
        file_chunk_indices[relative_path] = node.metadata["chunk_index"] + 1
    return nodes, files


def _metadata_connection():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is required to build the assistant index.")
    return psycopg2.connect(DATABASE_URL)


def _embedding_batches(
    nodes: Sequence[TextNode], batch_size: int = 32, max_retries: int = 5
) -> List[List[float]]:
    if not EMBEDDING_API_KEY:
        raise RuntimeError("EMBEDDING_API_KEY or LLM_API_KEY is required for indexing.")
    if not EMBEDDING_MODEL or EMBEDDING_DIM is None:
        raise RuntimeError("EMBEDDING_MODEL and EMBEDDING_DIM are required for indexing.")

    vectors: List[List[float]] = []
    batch_count = (len(nodes) + batch_size - 1) // batch_size
    for batch_number, start in enumerate(range(0, len(nodes), batch_size), 1):
        batch = nodes[start : start + batch_size]
        logger.info("Embedding batch %s/%s (%s chunks)", batch_number, batch_count, len(batch))
        for attempt in range(max_retries + 1):
            try:
                batch_vectors = embed_texts([node.text for node in batch])
                break
            except APIStatusError as error:
                status_code = getattr(error, "status_code", None)
                if status_code != 429 or attempt >= max_retries:
                    raise RuntimeError(
                        f"Embedding request failed with HTTP {status_code or 'error'}."
                    ) from None
                delay = min(2**attempt, 30)
                logger.warning(
                    "Embedding provider rate-limited batch %s/%s; retrying in %s seconds.",
                    batch_number,
                    batch_count,
                    delay,
                )
                time.sleep(delay)
        if any(len(vector) != EMBEDDING_DIM for vector in batch_vectors):
            raise RuntimeError("Embedding provider returned a vector with the wrong dimension.")
        vectors.extend(batch_vectors)
    return vectors


def _vector_store() -> PGVectorStore:
    if EMBEDDING_DIM is None:
        raise RuntimeError("EMBEDDING_DIM is required to create the assistant vector store.")
    sync_url, async_url = vector_store_connection_urls()
    return PGVectorStore.from_params(
        connection_string=sync_url,
        async_connection_string=async_url,
        table_name=INDEX_NAME,
        schema_name="public",
        embed_dim=EMBEDDING_DIM,
        perform_setup=True,
        hnsw_kwargs=None,
    )


def _replace_own_rows(store: PGVectorStore, nodes: Sequence[TextNode]) -> int:
    store.add([])
    with _metadata_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"DELETE FROM public.{VECTOR_TABLE_NAME};"
            )
        connection.commit()

    for start in range(0, len(nodes), 32):
        store.add(list(nodes[start : start + 32]))

    with _metadata_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT COUNT(*) FROM public.{VECTOR_TABLE_NAME};")
            return int(cursor.fetchone()[0])


def verify_sample_ranges(nodes: Sequence[TextNode], sample_size: int = 5) -> List[str]:
    verified = []
    for node in nodes[:sample_size]:
        relative_path = node.metadata["file_path"]
        start_line = int(node.metadata["start_line"])
        end_line = int(node.metadata["end_line"])
        source_lines = (PROJECT_ROOT / relative_path).read_text(encoding="utf-8").splitlines()
        source_slice = "\n".join(source_lines[start_line - 1 : end_line]).strip()
        if not source_slice or node.text.strip() not in source_slice:
            raise RuntimeError(
                f"Chunk line-range verification failed for {relative_path}:{start_line}-{end_line}."
            )
        verified.append(f"{relative_path}:{start_line}-{end_line}")
    return verified


def run_indexing(dry_run: bool = False) -> None:
    nodes, files = load_clean_nodes()
    verified_ranges = verify_sample_ranges(nodes)
    print(f"Files: {len(files)}; chunks: {len(nodes)}")
    chunk_counts: Dict[str, int] = {}
    for node in nodes:
        relative_path = node.metadata["file_path"]
        chunk_counts[relative_path] = chunk_counts.get(relative_path, 0) + 1
    print("Inventory: path | bytes | chunks")
    for path in files:
        relative_path = path.relative_to(PROJECT_ROOT).as_posix()
        print(
            f"{relative_path} | {path.stat().st_size} | "
            f"{chunk_counts.get(relative_path, 0)}"
        )
    print("Verified sample chunk ranges: " + ", ".join(verified_ranges))
    if dry_run:
        print("Dry run complete; no embeddings or database writes were performed.")
        return

    ensure_metadata_table()
    if EMBEDDING_MODEL is None or EMBEDDING_DIM is None:
        raise RuntimeError("EMBEDDING_MODEL and EMBEDDING_DIM are required for indexing.")
    try:
        validate_index_metadata(require_ready=False)
    except RuntimeError as error:
        if "metadata is missing" not in str(error):
            raise

    record_index_status("building", len(nodes))
    try:
        vectors = _embedding_batches(nodes)
        if len(vectors) != len(nodes):
            raise RuntimeError("Embedding count did not match the number of source chunks.")
        for node, vector in zip(nodes, vectors):
            node.embedding = vector
        store = _vector_store()
        row_count = _replace_own_rows(store, nodes)
        if row_count != len(nodes):
            raise RuntimeError(
                f"Indexed row count mismatch: expected {len(nodes)}, stored {row_count}."
            )
        record_index_status("ready", row_count)
    except Exception:
        record_index_status("failed", 0)
        raise

    validate_index_metadata()
    print(
        f"Index ready: {row_count} rows, {EMBEDDING_DIM} dimensions, "
        f"model {EMBEDDING_MODEL}."
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description="Build the Ask GitMetrics LlamaIndex.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scan and split approved files without embeddings or database writes.",
    )
    arguments = parser.parse_args()
    run_indexing(dry_run=arguments.dry_run)


if __name__ == "__main__":
    main()
