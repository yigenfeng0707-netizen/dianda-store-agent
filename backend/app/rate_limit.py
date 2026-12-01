"""进程内滑动窗口限流；多进程部署需在网关层汇总限流。"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class ChatRateLimiter:
    def __init__(self, per_session: int = 20, per_ip: int = 60, window_seconds: float = 60.0):
        self.per_session = max(1, per_session)
        self.per_ip = max(1, per_ip)
        self.window_seconds = window_seconds
        self._session_hits: dict[str, deque[float]] = defaultdict(deque)
        self._ip_hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._last_cleanup = time.monotonic()

    def _prune(self, hits: deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while hits and hits[0] <= cutoff:
            hits.popleft()

    def _allow(self, hits: dict[str, deque[float]], key: str, limit: int, now: float) -> bool:
        queue = hits[key]
        self._prune(queue, now)
        if len(queue) >= limit:
            return False
        queue.append(now)
        return True

    def allow(self, session_id: str, ip: str) -> bool:
        now = time.monotonic()
        with self._lock:
            # 两个计数必须同时成功，避免超限请求仍消耗另一个窗口配额。
            session_allowed = self._allow(self._session_hits, session_id, self.per_session, now)
            ip_allowed = self._allow(self._ip_hits, ip, self.per_ip, now)
            if not (session_allowed and ip_allowed):
                return False
            if now - self._last_cleanup >= self.window_seconds:
                for mapping in (self._session_hits, self._ip_hits):
                    for key in list(mapping):
                        self._prune(mapping[key], now)
                        if not mapping[key]:
                            del mapping[key]
                self._last_cleanup = now
            return True
