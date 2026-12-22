import unittest
from unittest.mock import patch

from backend.assistant import limits


class _Cursor:
    def __init__(self, rows):
        self.rows = iter(rows)
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, _params=None):
        self.statements.append(query)

    def fetchone(self):
        return next(self.rows)


class _Connection:
    def __init__(self, cursor):
        self._cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def cursor(self):
        return self._cursor


class AssistantRateLimitTests(unittest.TestCase):
    def _check(self, rows, is_demo=False):
        cursor = _Cursor(rows)
        connection = _Connection(cursor)
        with patch.object(limits, "DATABASE_URL", "postgresql://test"), \
                patch.object(limits.psycopg2, "connect", return_value=connection), \
                patch.object(limits, "CHAT_USER_RPM", 20), \
                patch.object(limits, "CHAT_USER_DAILY_CAP", 100), \
                patch.object(limits, "CHAT_DEMO_USER_RPM", 5), \
                patch.object(limits, "CHAT_DEMO_USER_DAILY_CAP", 25), \
                patch.object(limits, "CHAT_GLOBAL_DAILY_CAP", 200):
            result = limits.AssistantRateLimiter().check_limits(7, is_demo=is_demo)
        return result, cursor.statements

    def test_regular_user_minute_limit_is_persistent_and_returns_retry(self):
        result, statements = self._check(
            rows=[(20, 17), (20, 60), (40,)],
        )

        self.assertEqual(
            result,
            (False, "You can send at most 20 assistant messages per minute.", 17),
        )
        self.assertFalse(any("INSERT INTO public.assistant_request_log" in sql for sql in statements))

    def test_demo_user_uses_stricter_minute_limit(self):
        result, statements = self._check(
            rows=[(5, 23), (5, 60), (10,)],
            is_demo=True,
        )

        self.assertEqual(
            result,
            (False, "You can send at most 5 assistant messages per minute.", 23),
        )
        self.assertFalse(any("INSERT INTO public.assistant_request_log" in sql for sql in statements))

    def test_allowed_request_is_recorded_in_postgres(self):
        result, statements = self._check(
            rows=[(0, 1), (0, 60), (0,)],
        )

        self.assertEqual(result, (True, None, None))
        self.assertTrue(any("INSERT INTO public.assistant_request_log" in sql for sql in statements))


if __name__ == "__main__":
    unittest.main()
