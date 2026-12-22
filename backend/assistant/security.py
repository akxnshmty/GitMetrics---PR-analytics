"""Ask GitMetrics - Security & Guardrails (security.py)

Input validation, prompt injection detection, and secret sanitization.
"""

import re
from typing import Tuple, Optional, Any

from backend.assistant.config import CHAT_MAX_MSG_LEN

# Common injection patterns to guard against
PROMPT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|above|prior)\s+(instructions|prompts|rules)", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|above|prior)\s+(instructions|prompts|rules)", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+in\s+developer\s+mode", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?(system\s+prompt|hidden\s+instructions|master\s+prompt)", re.IGNORECASE),
    re.compile(r"print\s+(the\s+)?(system\s+prompt|initial\s+prompt)", re.IGNORECASE),
]

# Sensitive pattern matching for output sanitization
SECRET_PATTERNS = [
    (re.compile(r"\b(?:sk-[a-zA-Z0-9_-]{20,}|[a-zA-Z]{2,5}_[a-zA-Z0-9_-]{30,})\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bAIzaSy[a-zA-Z0-9_-]{33}\b", re.IGNORECASE), "[REDACTED_API_KEY]"),
    (re.compile(r"\bgh[pousr]_[a-zA-Z0-9]{20,}\b", re.IGNORECASE), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"Bearer\s+eyJ[a-zA-Z0-9_.-]+", re.IGNORECASE), "Bearer [REDACTED_JWT]"),
    (re.compile(r"eyJ[a-zA-Z0-9_-]{20,}\.eyJ[a-zA-Z0-9_-]{20,}\.[a-zA-Z0-9_-]{20,}", re.IGNORECASE), "[REDACTED_JWT]"),
    (re.compile(r"postgresql://[^:]+:[^@]+@[^/]+/[^?\s]+", re.IGNORECASE), "postgresql://[REDACTED_DATABASE_URL]"),
]


def validate_user_message(message: Any) -> Tuple[bool, Optional[str]]:
    """Validates message type, presence, and max length."""
    if not isinstance(message, str):
        return False, "Message must be a string."
    
    cleaned = message.strip()
    if not cleaned:
        return False, "Message cannot be empty."

    if len(cleaned) > CHAT_MAX_MSG_LEN:
        return False, f"Message exceeds the maximum allowed length of {CHAT_MAX_MSG_LEN} characters."

    return True, None


def check_prompt_injection(message: str) -> bool:
    """Returns True if the message appears to contain prompt injection attempts."""
    for pattern in PROMPT_INJECTION_PATTERNS:
        if pattern.search(message):
            return True
    return False


def sanitize_output(text: str) -> str:
    """Redacts any sensitive tokens, API keys, or credentials from output."""
    sanitized = text
    for pattern, replacement in SECRET_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


class StreamingOutputSanitizer:
    """Keeps a short lookahead so credentials split across stream chunks are redacted."""

    def __init__(self, lookahead: int = 512):
        self._buffer = ""
        self._lookahead = lookahead

    def feed(self, text: str, final: bool = False) -> str:
        self._buffer += text
        if final:
            output = sanitize_output(self._buffer)
            self._buffer = ""
            return output
        if len(self._buffer) <= self._lookahead:
            return ""

        boundary = len(self._buffer) - self._lookahead
        for pattern, _ in SECRET_PATTERNS:
            for match in pattern.finditer(self._buffer):
                if match.start() < boundary < match.end():
                    boundary = match.start()
        output = sanitize_output(self._buffer[:boundary])
        self._buffer = self._buffer[boundary:]
        return output
