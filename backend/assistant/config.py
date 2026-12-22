"""Configuration for Ask GitMetrics Assistant."""

import os
from typing import Optional

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", OPENROUTER_BASE_URL).rstrip("/")
LLM_MODEL: str = os.getenv("LLM_MODEL", "").strip()
LLM_API_KEY: Optional[str] = os.getenv("LLM_API_KEY") or None
LLM_FALLBACK_MODEL: Optional[str] = os.getenv("LLM_FALLBACK_MODEL") or None
LLM_MAX_TOKENS: int = int(os.getenv("LLM_MAX_TOKENS") or "1500")
if LLM_MAX_TOKENS < 1:
    raise ValueError("LLM_MAX_TOKENS must be a positive integer.")

EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "").strip()
EMBEDDING_DIM_VALUE = os.getenv("EMBEDDING_DIM") or os.getenv("EMBEDDING_DIMENSIONS")
EMBEDDING_DIM: Optional[int] = int(EMBEDDING_DIM_VALUE) if EMBEDDING_DIM_VALUE else None
if EMBEDDING_DIM is not None and EMBEDDING_DIM <= 0:
    raise ValueError("EMBEDDING_DIM must be a positive integer.")

EMBEDDING_BASE_URL: str = (
    os.getenv("EMBEDDING_BASE_URL") or LLM_BASE_URL
).rstrip("/")
EMBEDDING_API_KEY: Optional[str] = os.getenv("EMBEDDING_API_KEY") or LLM_API_KEY

DATABASE_URL: str = os.getenv("DATABASE_URL", "")

CHAT_MAX_MSG_LEN: int = int(os.getenv("CHAT_MAX_MSG_LEN", "2000"))
CHAT_USER_RPM: int = int(os.getenv("CHAT_USER_RPM", "20"))
CHAT_USER_DAILY_CAP: int = int(os.getenv("CHAT_USER_DAILY_CAP", "100"))
CHAT_DEMO_USER_RPM: int = int(os.getenv("CHAT_DEMO_USER_RPM", "5"))
CHAT_DEMO_USER_DAILY_CAP: int = int(os.getenv("CHAT_DEMO_USER_DAILY_CAP", "25"))
CHAT_GLOBAL_DAILY_CAP: int = int(
    os.getenv("CHAT_GLOBAL_DAILY_CAP") or os.getenv("CHAT_DAILY_CAP", "200")
)
