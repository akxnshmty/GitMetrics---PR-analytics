"""PostgreSQL-backed per-user and global limits for Ask GitMetrics."""

import logging
from typing import Optional, Tuple

import psycopg2

from backend.assistant.config import (
    CHAT_DEMO_USER_DAILY_CAP,
    CHAT_DEMO_USER_RPM,
    CHAT_GLOBAL_DAILY_CAP,
    CHAT_USER_DAILY_CAP,
    CHAT_USER_RPM,
    DATABASE_URL,
)


logger = logging.getLogger(__name__)
RATE_TABLE = "public.assistant_request_log"
LOCK_ID = 7943212345
UTC_DAY_START = "(date_trunc('day', NOW() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC')"
UTC_NEXT_DAY = "((date_trunc('day', NOW() AT TIME ZONE 'UTC') + INTERVAL '1 day') AT TIME ZONE 'UTC')"


class AssistantRateLimiter:
    def check_limits(
        self, user_id: int, is_demo: bool = False
    ) -> Tuple[bool, Optional[str], Optional[int]]:
        if not DATABASE_URL:
            raise RuntimeError("DATABASE_URL is required for assistant rate limits.")

        per_minute_cap = CHAT_DEMO_USER_RPM if is_demo else CHAT_USER_RPM
        per_day_cap = CHAT_DEMO_USER_DAILY_CAP if is_demo else CHAT_USER_DAILY_CAP
        try:
            with psycopg2.connect(DATABASE_URL) as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        f"""
                        CREATE TABLE IF NOT EXISTS {RATE_TABLE} (
                            id BIGSERIAL PRIMARY KEY,
                            user_id BIGINT NOT NULL,
                            is_demo BOOLEAN NOT NULL DEFAULT FALSE,
                            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                        );
                        CREATE INDEX IF NOT EXISTS idx_assistant_request_log_user_time
                            ON {RATE_TABLE} (user_id, created_at);
                        CREATE INDEX IF NOT EXISTS idx_assistant_request_log_time
                            ON {RATE_TABLE} (created_at);
                        """
                    )
                    cursor.execute("SELECT pg_advisory_xact_lock(%s);", (LOCK_ID,))
                    cursor.execute(
                        f"""
                        SELECT COUNT(*),
                               COALESCE(
                                   CEIL(EXTRACT(EPOCH FROM (
                                       MIN(created_at) + INTERVAL '1 minute' - NOW()
                                   ))),
                                   1
                               )
                        FROM {RATE_TABLE}
                        WHERE user_id = %s
                          AND created_at >= NOW() - INTERVAL '1 minute';
                        """,
                        (user_id,),
                    )
                    minute_count, minute_retry = cursor.fetchone()
                    cursor.execute(
                        f"""
                        SELECT COUNT(*),
                               CEIL(EXTRACT(EPOCH FROM (
                                   {UTC_NEXT_DAY} - NOW()
                               )))
                        FROM {RATE_TABLE}
                        WHERE user_id = %s
                          AND created_at >= {UTC_DAY_START};
                        """,
                        (user_id,),
                    )
                    user_day_count, day_retry = cursor.fetchone()
                    cursor.execute(
                        f"""
                        SELECT COUNT(*)
                        FROM {RATE_TABLE}
                        WHERE created_at >= {UTC_DAY_START};
                        """
                    )
                    global_day_count = cursor.fetchone()[0]

                    if global_day_count >= CHAT_GLOBAL_DAILY_CAP:
                        return (
                            False,
                            "The assistant has reached its daily capacity. Please try again after the daily reset.",
                            max(1, int(day_retry)),
                        )
                    if user_day_count >= per_day_cap:
                        return (
                            False,
                            "You have reached your daily assistant limit. Please try again after the daily reset.",
                            max(1, int(day_retry)),
                        )
                    if minute_count >= per_minute_cap:
                        return (
                            False,
                            f"You can send at most {per_minute_cap} assistant messages per minute.",
                            max(1, int(minute_retry)),
                        )

                    cursor.execute(
                        f"INSERT INTO {RATE_TABLE} (user_id, is_demo) VALUES (%s, %s);",
                        (user_id, is_demo),
                    )
            return True, None, None
        except psycopg2.Error as error:
            logger.error("Assistant rate-limit check failed (%s).", type(error).__name__)
            raise RuntimeError("Assistant rate limits are temporarily unavailable.") from error


assistant_limiter = AssistantRateLimiter()
