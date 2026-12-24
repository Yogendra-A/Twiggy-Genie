from collections import defaultdict, deque
import time

from app.core.exceptions import AppError


class SlidingWindowRateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, max_requests: int, window_seconds: int) -> None:
        if max_requests <= 0 or window_seconds <= 0:
            return

        now = time.monotonic()
        cutoff = now - window_seconds
        bucket = self._hits[key]

        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= max_requests:
            raise AppError(
                code="RATE_LIMIT_EXCEEDED",
                message="Too many token requests; please retry shortly",
                status_code=429,
            )

        bucket.append(now)

    def reset(self) -> None:
        self._hits.clear()


eval_rate_limiter = SlidingWindowRateLimiter()
chat_rate_limiter = SlidingWindowRateLimiter()
