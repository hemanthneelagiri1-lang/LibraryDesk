import threading
import time
from collections import defaultdict, deque

_LOCK = threading.Lock()
_BUCKETS = defaultdict(deque)


def check_rate_limit(key: str, max_requests: int, window_seconds: int):
    """
    Thread-safe sliding window rate limiter.
    Returns (allowed: bool, retry_after_seconds: int).
    """
    now = time.monotonic()
    cutoff = now - window_seconds
    with _LOCK:
        dq = _BUCKETS[key]
        while dq and dq[0] < cutoff:
            dq.popleft()
        if len(dq) >= max_requests:
            retry_after = max(1, int(dq[0] + window_seconds - now) + 1)
            return False, retry_after
        dq.append(now)
        return True, 0


def reset_rate_limits():
    """Clear in-memory rate limit buckets (primarily for test isolation)."""
    with _LOCK:
        _BUCKETS.clear()
