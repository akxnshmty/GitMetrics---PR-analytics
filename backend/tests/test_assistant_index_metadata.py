import unittest
from unittest.mock import patch

from backend.assistant import index_metadata


class _Cursor:
    def __init__(self, row):
        self.row = row

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, *_args):
        return None

    def fetchone(self):
        return self.row


class _Connection:
    def __init__(self, row):
        self._cursor = _Cursor(row)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def cursor(self):
        return self._cursor


class AssistantIndexMetadataTests(unittest.TestCase):
    def _validate(self, row):
        connection = _Connection(row)
        with patch.object(index_metadata, "DATABASE_URL", "postgresql://test"), \
                patch.object(index_metadata, "EMBEDDING_MODEL", "openai/text-embedding-3-small"), \
                patch.object(index_metadata, "EMBEDDING_DIM", 1536), \
                patch.object(index_metadata, "_connection", return_value=connection):
            return index_metadata.validate_index_metadata()

    def test_matching_ready_metadata_is_accepted(self):
        self.assertEqual(
            self._validate(("openai/text-embedding-3-small", 1536, "ready")),
            ("openai/text-embedding-3-small", 1536, "ready"),
        )

    def test_dimension_mismatch_fails_loudly(self):
        with self.assertRaisesRegex(RuntimeError, "configuration mismatch"):
            self._validate(("openai/text-embedding-3-small", 768, "ready"))

    def test_pending_index_is_not_queryable(self):
        with self.assertRaisesRegex(RuntimeError, "not ready"):
            self._validate(("openai/text-embedding-3-small", 1536, "pending"))


if __name__ == "__main__":
    unittest.main()
