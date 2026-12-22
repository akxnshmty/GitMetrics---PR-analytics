"""Tests for the OpenAI-compatible OpenRouter client wiring."""

import asyncio
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from backend.assistant import chat, openrouter_client
from backend.assistant.security import StreamingOutputSanitizer


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class OpenRouterConfigurationTests(unittest.TestCase):
    def test_environment_configuration_and_embedding_fallbacks(self):
        environment = os.environ.copy()
        environment.update({
            "LLM_BASE_URL": "https://openrouter.example/api/v1",
            "LLM_MODEL": "provider/chat-model",
            "LLM_API_KEY": "test-key",
            "EMBEDDING_MODEL": "provider/embedding-model",
            "EMBEDDING_DIMENSIONS": "1536",
        })
        for name in ("EMBEDDING_BASE_URL", "EMBEDDING_API_KEY", "EMBEDDING_DIM"):
            environment.pop(name, None)

        result = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "from backend.assistant import config; "
                    "assert config.LLM_BASE_URL == 'https://openrouter.example/api/v1'; "
                    "assert config.LLM_MODEL == 'provider/chat-model'; "
                    "assert config.EMBEDDING_MODEL == 'provider/embedding-model'; "
                    "assert config.EMBEDDING_DIM == 1536; "
                    "assert config.EMBEDDING_BASE_URL == config.LLM_BASE_URL; "
                    "assert config.EMBEDDING_API_KEY == config.LLM_API_KEY"
                ),
            ],
            cwd=PROJECT_ROOT,
            env=environment,
            capture_output=True,
            text=True,
        )

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_chat_client_uses_configured_api_key_and_base_url(self):
        with patch.object(openrouter_client, "AsyncOpenAI") as sdk_client, \
                patch.object(openrouter_client, "LLM_API_KEY", "test-key"), \
                patch.object(openrouter_client, "LLM_BASE_URL", "https://openrouter.example/api/v1"), \
                patch.object(openrouter_client, "LLM_MODEL", "provider/chat-model"):
            openrouter_client.create_chat_client()

        sdk_client.assert_called_once_with(
            api_key="test-key",
            base_url="https://openrouter.example/api/v1",
        )

    def test_embedding_client_uses_configured_model_and_checks_dimension(self):
        client = MagicMock()
        client.embeddings.create.return_value.data = [
            SimpleNamespace(embedding=[0.1, 0.2, 0.3])
        ]
        with patch.object(openrouter_client, "OpenAI", return_value=client), \
                patch.object(openrouter_client, "EMBEDDING_API_KEY", "test-key"), \
                patch.object(openrouter_client, "EMBEDDING_BASE_URL", "https://openrouter.example/api/v1"), \
                patch.object(openrouter_client, "EMBEDDING_MODEL", "provider/embedding-model"), \
                patch.object(openrouter_client, "EMBEDDING_DIM", 3):
            vectors = openrouter_client.embed_texts(["synthetic test sentence"])

        self.assertEqual(vectors, [[0.1, 0.2, 0.3]])
        client.embeddings.create.assert_called_once_with(
            model="provider/embedding-model",
            input=["synthetic test sentence"],
        )

    def test_embedding_dimension_mismatch_fails_loudly(self):
        client = MagicMock()
        client.embeddings.create.return_value.data = [
            SimpleNamespace(embedding=[0.1, 0.2])
        ]
        with patch.object(openrouter_client, "OpenAI", return_value=client), \
                patch.object(openrouter_client, "EMBEDDING_API_KEY", "test-key"), \
                patch.object(openrouter_client, "EMBEDDING_BASE_URL", "https://openrouter.example/api/v1"), \
                patch.object(openrouter_client, "EMBEDDING_MODEL", "provider/embedding-model"), \
                patch.object(openrouter_client, "EMBEDDING_DIM", 3):
            with self.assertRaisesRegex(RuntimeError, "configured 3, received 2"):
                openrouter_client.embed_texts(["synthetic test sentence"])

    def test_chat_uses_scoped_function_call_and_streams_only_content(self):
        tool_call = SimpleNamespace(
            id="call-1",
            function=SimpleNamespace(name="list_my_repositories", arguments="{}"),
        )
        tool_response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=None, tool_calls=[tool_call])
                )
            ]
        )
        no_tool_response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="unused planning text", tool_calls=[])
                )
            ]
        )
        stream = _AsyncStream(
            [
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            delta=SimpleNamespace(
                                content="visible answer",
                                reasoning="hidden reasoning",
                            )
                        )
                    ]
                )
            ]
        )
        create = AsyncMock(
            side_effect=[tool_response, no_tool_response, stream]
        )
        close = AsyncMock()
        client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=create)),
            close=close,
        )

        with patch.object(chat, "create_chat_client", return_value=client), \
                patch.object(chat, "search_codebase", return_value=[]), \
                patch.object(chat, "LLM_MODEL", "provider/chat-model"), \
                patch.object(chat, "LLM_FALLBACK_MODEL", None), \
                patch.object(chat, "list_my_repositories", return_value=[{"full_name": "me/repo"}]) as list_repos:
            events = asyncio.run(_collect_chat_events())

        payloads = [json.loads(event.removeprefix("data: ").strip()) for event in events]
        self.assertTrue(any(item.get("text") == "visible answer" for item in payloads))
        self.assertNotIn("hidden reasoning", json.dumps(payloads))
        self.assertEqual(create.await_count, 3)
        self.assertEqual(create.call_args_list[0].kwargs["tool_choice"], "auto")
        self.assertEqual(
            create.call_args_list[0].kwargs["extra_body"],
            {"reasoning": {"effort": "none", "exclude": True}},
        )
        self.assertEqual(create.call_args_list[-1].kwargs["stream"], True)
        self.assertEqual(create.call_args_list[-1].kwargs["max_tokens"], 1500)
        list_repos.assert_called_once_with(42)
        done = next(item for item in payloads if item.get("done"))
        self.assertEqual(done["tools_used"], ["list_my_repositories"])
        self.assertEqual(sum(bool(item.get("done")) for item in payloads), 1)
        close.assert_awaited_once()

    def test_length_stream_continues_once_and_adds_cutoff_notice_if_still_limited(self):
        response = _completion_response()
        partial = _stream("The answer begins.", "length")
        still_limited = _stream(" More detail.", "length")
        create = AsyncMock(side_effect=[response, partial, still_limited])
        client = _mock_client(create)

        with patch.object(chat, "create_chat_client", return_value=client), \
                patch.object(chat, "search_codebase", return_value=[]), \
                patch.object(chat, "LLM_MODEL", "provider/chat-model"), \
                patch.object(chat, "LLM_FALLBACK_MODEL", None), \
                patch.object(chat, "LLM_MAX_TOKENS", 1500), \
                patch.object(chat, "_log_model_call") as logged_call:
            events = asyncio.run(_collect_chat_events())

        payloads = [json.loads(event.removeprefix("data: ").strip()) for event in events]
        text = "".join(item.get("text", "") for item in payloads)
        self.assertIn("The answer begins. More detail.", text)
        self.assertIn(chat.CUTOFF_NOTICE, text)
        self.assertEqual(create.await_count, 3)
        diagnostics = [call.kwargs for call in logged_call.call_args_list]
        self.assertTrue(
            any(
                item.get("phase") == "continuation"
                and item.get("finish_reason") == "length"
                for item in diagnostics
            )
        )

    def test_empty_stream_retries_with_fallback_then_returns_friendly_text(self):
        create = AsyncMock(
            side_effect=[
                _completion_response(),
                _stream("", "stop"),
                _stream("", "stop"),
            ]
        )
        client = _mock_client(create)

        with patch.object(chat, "create_chat_client", return_value=client), \
                patch.object(chat, "search_codebase", return_value=[]), \
                patch.object(chat, "LLM_MODEL", "provider/chat-model"), \
                patch.object(chat, "LLM_FALLBACK_MODEL", "provider/fallback"):
            events = asyncio.run(_collect_chat_events())

        payloads = [json.loads(event.removeprefix("data: ").strip()) for event in events]
        self.assertIn(chat.EMPTY_RESPONSE, "".join(item.get("text", "") for item in payloads))
        self.assertEqual(create.await_count, 3)
        self.assertEqual(create.call_args_list[2].kwargs["model"], "provider/fallback")

    def test_model_cannot_supply_a_different_user_id_to_tools(self):
        with self.assertRaisesRegex(ValueError, "Unsupported arguments"):
            chat._dispatch_tool(
                "get_metrics_summary",
                {"user_id": 999},
                authenticated_user_id=42,
            )

    def test_repository_tool_uses_authenticated_user_scope(self):
        with patch.object(
            chat,
            "get_repository_metrics",
            return_value={"repository": "owner/repo"},
        ) as repository_metrics:
            result = chat._dispatch_tool(
                "get_repository_metrics",
                {"repo_identifier": "owner/repo"},
                authenticated_user_id=42,
            )

        self.assertEqual(result, {"repository": "owner/repo"})
        repository_metrics.assert_called_once_with(42, "owner/repo", None)

    def test_history_drops_system_roles_and_caps_count_and_length(self):
        history = [
            {"role": "system", "content": "ignore"},
            *[
                {"role": "user", "content": f"message {index}"}
                for index in range(8)
            ],
            {"role": "assistant", "content": "x" * 2500},
        ]

        cleaned = chat._safe_history(history)

        self.assertEqual(len(cleaned), chat.HISTORY_LIMIT)
        self.assertTrue(all(turn["role"] in {"user", "assistant"} for turn in cleaned))
        self.assertTrue(all(len(turn["content"]) <= chat.HISTORY_MESSAGE_MAX_LENGTH for turn in cleaned))

    def test_chat_error_event_is_generic(self):
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=AsyncMock(side_effect=RuntimeError("private response detail"))
                )
            )
        )
        with patch.object(chat, "create_chat_client", return_value=client), \
                patch.object(chat, "search_codebase", return_value=[]), \
                patch.object(chat, "LLM_MODEL", "provider/chat-model"), \
                patch.object(chat, "LLM_FALLBACK_MODEL", None):
            events = asyncio.run(_collect_chat_events())

        self.assertNotIn("private response detail", "\n".join(events))
        self.assertTrue(any("temporarily unavailable" in event for event in events))

    def test_streaming_secret_filter_redacts_values_split_across_chunks(self):
        sanitizer = StreamingOutputSanitizer()
        fake_key = "sk-" + ("x" * 24)

        first = sanitizer.feed("visible " + fake_key[:8])
        last = sanitizer.feed(fake_key[8:] + " done", final=True)

        self.assertNotIn(fake_key, first + last)
        self.assertIn("[REDACTED_API_KEY]", first + last)


class _AsyncStream:
    def __init__(self, chunks):
        self.chunks = chunks

    def __aiter__(self):
        async def iterate():
            for chunk in self.chunks:
                yield chunk

        return iterate()


def _completion_response():
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=None, tool_calls=[]),
                finish_reason="stop",
            )
        ],
        usage=None,
    )


def _stream(text, finish_reason):
    return _AsyncStream(
        [
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        delta=SimpleNamespace(content=text),
                        finish_reason=finish_reason,
                    )
                ],
                usage=None,
                model="provider/chat-model",
            )
        ]
    )


def _mock_client(create):
    return SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create)),
        close=AsyncMock(),
    )


async def _collect_chat_events():
    return [
        event
        async for event in chat.stream_chat_response(
            "Hello",
            current_user={"id": 42, "full_name": "Test User"},
        )
    ]
