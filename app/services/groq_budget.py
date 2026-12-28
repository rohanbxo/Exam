"""How many of today's requests the Groq account has used, as Groq itself reports it.

Inkling's own count is lost whenever a free server sleeps. Groq's isn't, and it comes with
every reply. It also includes what the key's owner uses elsewhere.
"""

import time
from threading import Lock
from typing import Mapping, Optional

from app.config import settings
from app.services.limits import DAY, LimitReached

_lock = Lock()
_limit: Optional[int] = None
_used = 0.0
_noted_at = 0.0


def note(headers: Mapping[str, str]) -> None:
    global _limit, _used, _noted_at
    try:
        limit = int(headers["x-ratelimit-limit-requests"])
        remaining = int(headers["x-ratelimit-remaining-requests"])
    except (KeyError, ValueError):
        return
    with _lock:
        _limit, _used, _noted_at = limit, limit - remaining, time.time()


def check(requests: int) -> None:
    """Refuse a visitor's requests if the rest of the day's are kept for the key's owner."""
    with _lock:
        if _limit is None:
            return  # Not known until Groq has answered once.
        # Used requests come back evenly over the day.
        used = max(0.0, _used - (time.time() - _noted_at) * _limit / DAY)
    if used + requests > settings.all_visitors_daily_requests:
        raise LimitReached("Inkling has answered as much as it can today. Try again tomorrow.")


async def note_reply(response) -> None:
    note(response.headers)
