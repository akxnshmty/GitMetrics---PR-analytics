"""In-process sliding-window limits for authentication endpoints."""

from collections import defaultdict, deque
from math import ceil
from threading import Lock
from time import monotonic
from typing import Callable, Deque, Dict, List, Optional, Tuple


RateLimit = Tuple[str, int, float]


class AuthRateLimiter:
    def __init__(
        self,
        login_ip_limit: int = 20,
        login_identity_limit: int = 5,
        signup_ip_limit: int = 5,
        login_window_seconds: float = 900,
        signup_window_seconds: float = 3600,
        demo_ip_limit: int = 10,
        demo_window_seconds: float = 900,
        clock: Callable[[], float] = monotonic,
    ):
        self.login_ip_limit = login_ip_limit
        self.login_identity_limit = login_identity_limit
        self.signup_ip_limit = signup_ip_limit
        self.demo_ip_limit = demo_ip_limit
        self.demo_window_seconds = demo_window_seconds
        self.login_window_seconds = login_window_seconds
        self.signup_window_seconds = signup_window_seconds
        self._clock = clock
        self._attempts: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check_login(self, client_ip: str, email: str) -> Optional[int]:
        retry_after = self._check_and_record(
            [
                (f"login:ip:{client_ip}", self.login_ip_limit, self.login_window_seconds),
                (
                    f"login:identity:{client_ip}:{email}",
                    self.login_identity_limit,
                    self.login_window_seconds,
                ),
            ]
        )
        return ceil(retry_after) if retry_after is not None else None

    def check_signup(self, client_ip: str) -> Optional[int]:
        retry_after = self._check_and_record(
            [
                (f"signup:ip:{client_ip}", self.signup_ip_limit, self.signup_window_seconds),
            ]
        )
        return ceil(retry_after) if retry_after is not None else None

    def check_demo(self, client_ip: str) -> Optional[int]:
        retry_after = self._check_and_record(
            [
                (f"demo:ip:{client_ip}", self.demo_ip_limit, self.demo_window_seconds),
            ]
        )
        return ceil(retry_after) if retry_after is not None else None

    def _check_and_record(self, limits: List[RateLimit]) -> Optional[float]:
        now = self._clock()
        with self._lock:
            self._remove_expired_buckets(now)
            retry_after = None
            for key, limit, window_seconds in limits:
                attempts = self._attempts[key]
                cutoff = now - window_seconds
                while attempts and attempts[0] <= cutoff:
                    attempts.popleft()
                if len(attempts) >= limit:
                    wait = attempts[0] + window_seconds - now
                    retry_after = max(retry_after or 0, wait)

            if retry_after is not None:
                return retry_after

            for key, _, _ in limits:
                self._attempts[key].append(now)
            return None

    def _remove_expired_buckets(self, now: float) -> None:
        for key, attempts in list(self._attempts.items()):
            if key.startswith("signup:"):
                window_seconds = self.signup_window_seconds
            elif key.startswith("demo:"):
                window_seconds = self.demo_window_seconds
            else:
                window_seconds = self.login_window_seconds
            cutoff = now - window_seconds
            while attempts and attempts[0] <= cutoff:
                attempts.popleft()
            if not attempts:
                del self._attempts[key]
