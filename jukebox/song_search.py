import logging
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from threading import Lock

from selecta import MusicProvider, RateLimitedError

from jukebox.exceptions import SearchPausedError
from jukebox.models import Song

logger = logging.getLogger(__name__)

N_RESULTS: int = 10
CACHE_SECONDS: float = 3600.0
MAX_CACHE_SIZE: int = 1000
# Spotify counts all requests of the app over about 30 s and doesn't publish the limit. Playing the music uses the
# same limit, so searching stays well below what people report
WINDOW_SECONDS: float = 30.0
MAX_SEARCHES_PER_WINDOW: int = 30
DEFAULT_RETRY_SECONDS: float = 30.0


class SongSearch:
    """Search songs with as few requests as possible: playing the music goes first."""

    def __init__(self, provider: MusicProvider, clock: Callable[[], float] = time.monotonic) -> None:
        self._provider = provider
        self._clock = clock
        self._lock = Lock()
        self._cache: OrderedDict[str, tuple[float, list[Song]]] = OrderedDict()
        self._searched_at: deque[float] = deque()
        self._paused_until: float = 0.0

    def search(self, query: str) -> list[Song]:
        cache_key = " ".join(query.casefold().split())
        with self._lock:
            now = self._clock()
            if (cached := self._cache.get(cache_key)) and now - cached[0] < CACHE_SECONDS:
                return cached[1]
            self._reserve_request(now)
        try:
            songs = [Song.from_track(track) for track in self._provider.search_tracks(cache_key, limit=N_RESULTS)]
        except RateLimitedError as e:
            retry_after = e.retry_after or DEFAULT_RETRY_SECONDS
            logger.warning("Spotify limits the searches, pausing them for %s s", retry_after)
            self._paused_until = self._clock() + retry_after
            raise SearchPausedError(retry_after) from e
        with self._lock:
            self._cache[cache_key] = (self._clock(), songs)
            if len(self._cache) > MAX_CACHE_SIZE:
                self._cache.popitem(last=False)
        return songs

    def _reserve_request(self, now: float) -> None:
        if now < self._paused_until:
            raise SearchPausedError(self._paused_until - now)
        while self._searched_at and now - self._searched_at[0] >= WINDOW_SECONDS:
            self._searched_at.popleft()
        if len(self._searched_at) >= MAX_SEARCHES_PER_WINDOW:
            raise SearchPausedError(WINDOW_SECONDS - (now - self._searched_at[0]))
        self._searched_at.append(now)
