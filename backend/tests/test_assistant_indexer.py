import unittest
from unittest.mock import patch

from llama_index.core.schema import TextNode

from backend.assistant import index


class AssistantIndexerTests(unittest.TestCase):
    def test_explicit_and_pattern_exclusions(self):
        for path in (
            "docker-compose.yml",
            "frontend/src/index.css",
            "backend/tests/test_example.py",
            "backend/.env",
            "backend/data.db",
            "backend/docs/assistant_guide.md",
            "frontend/node_modules/package/index.js",
        ):
            self.assertTrue(index._is_excluded(path), path)

    def test_approved_sources_are_included(self):
        for path in (
            "backend/collector.py",
            "frontend/src/auth.jsx",
            "frontend/src/api.js",
        ):
            self.assertFalse(index._is_excluded(path), path)

    def test_secret_scan_detects_literals_but_not_environment_references(self):
        source = (
            "password = 'hardcoded-value'\n"
            "secret = os.getenv('APP_SECRET')\n"
        )
        self.assertEqual(index._secret_match_lines("sample.py", source), [1])

    def test_python_and_javascript_chunks_have_source_ranges(self):
        python_source = (
            "class Example:\n"
            "    def value(self):\n"
            "        return 1\n"
        )
        js_source = (
            "function value() {\n"
            "  return 1;\n"
            "}\n"
            "const result = value();\n"
        )
        for path, source in (
            ("sample.py", python_source),
            ("sample.jsx", js_source),
        ):
            with self.subTest(path=path):
                nodes = index._split_file(path, source)
                self.assertTrue(nodes)
                for node in nodes:
                    start = node.metadata["start_line"]
                    end = node.metadata["end_line"]
                    source_slice = "\n".join(source.splitlines()[start - 1 : end])
                    self.assertIn(node.text.strip(), source_slice)
                    self.assertEqual(node.metadata["file_path"], path)
                    self.assertEqual(node.metadata["language"], "python" if path.endswith(".py") else "javascript")

    def test_markdown_and_sql_keep_line_metadata(self):
        markdown = "# Heading\n\nA fact.\n\n## Next\n\nAnother fact.\n"
        sql = "SELECT 1;\n\nSELECT 2;\n"

        markdown_nodes = index._split_file("sample.md", markdown)
        sql_nodes = index._split_file("sample.sql", sql)

        self.assertGreaterEqual(len(markdown_nodes), 2)
        self.assertEqual(len(sql_nodes), 2)
        for node in markdown_nodes + sql_nodes:
            self.assertLessEqual(node.metadata["start_line"], node.metadata["end_line"])

    def test_dry_run_skips_embeddings_and_database_writes(self):
        node = TextNode(
            text="a source chunk",
            metadata={
                "file_path": "README.md",
                "start_line": 1,
                "end_line": 1,
                "language": "markdown",
            },
        )
        with patch.object(index, "load_clean_nodes", return_value=([node], [])), \
                patch.object(index, "verify_sample_ranges", return_value=["README.md:1-1"]), \
                patch.object(index, "_embedding_batches") as embed, \
                patch.object(index, "_metadata_connection") as database:
            index.run_indexing(dry_run=True)

        embed.assert_not_called()
        database.assert_not_called()


if __name__ == "__main__":
    unittest.main()
