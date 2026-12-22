import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from backend.assistant import retriever


class AssistantRetrieverTests(unittest.TestCase):
    def test_query_checks_metadata_and_returns_source_ranges(self):
        stored_node = SimpleNamespace(
            metadata={
                "file_path": "backend/main.py",
                "start_line": 10,
                "end_line": 15,
                "language": "python",
                "chunk_index": 2,
            },
            text="source text",
        )
        store = MagicMock()
        store.query.return_value = SimpleNamespace(
            nodes=[stored_node],
            similarities=[0.91],
        )

        with patch.object(retriever, "validate_index_metadata") as validate, \
                patch.object(retriever, "embed_query", return_value=[0.1, 0.2]), \
                patch.object(retriever, "_vector_store", return_value=store), \
                patch.object(retriever, "EMBEDDING_DIM", 2):
            results = retriever.search_codebase("question", top_k=1)

        validate.assert_called_once_with()
        self.assertEqual(
            results,
            [
                {
                    "file_path": "backend/main.py",
                    "start_line": 10,
                    "end_line": 15,
                    "language": "python",
                    "chunk_index": 2,
                    "content": "source text",
                    "score": 0.91,
                    "retrieval_mode": "vector_exact",
                }
            ],
        )

    def test_nonpositive_top_k_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "top_k must be positive"):
            retriever.search_codebase("question", top_k=0)


if __name__ == "__main__":
    unittest.main()
