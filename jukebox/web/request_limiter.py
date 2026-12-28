from collections import OrderedDict, deque
from collections.abc import Callable

WINDOW_SECONDS: float = 60.0
# A phone asks for the queue every 3 s, and a guest's own actions come on top
MAX_STATE_REQUESTS_PER_GUEST: int = 60
MAX_ACTIONS_PER_GUEST: int = 40
# A guest's id comes from their phone, so somebody can make up new ones: this holds for everyone together
MAX_ACTIONS_TOTAL: int = 600
MAX_STATE_REQUESTS_TOTAL: int = 3000
MAX_REMEMBERED_GUESTS: int = 500
EVERYONE: str = "*everyone*"


class RequestLimiter:
    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._requested_at: OrderedDict[tuple[str, bool], deque[float]] = OrderedDict()

    def is_allowed(self, guest_id: str, is_state: bool) -> bool:
        """Count a request, unless the guest or everyone together already made too many in the last minute."""
        max_per_guest = MAX_STATE_REQUESTS_PER_GUEST if is_state else MAX_ACTIONS_PER_GUEST
        max_total = MAX_STATE_REQUESTS_TOTAL if is_state else MAX_ACTIONS_TOTAL
        total = self._get_recent((EVERYONE, is_state))
        own = self._get_recent((f"guest {guest_id}", is_state))
        if len(total) >= max_total or len(own) >= max_per_guest:
            return False
        now = self._clock()
        total.append(now)
        own.append(now)
        return True

    def _get_recent(self, key: tuple[str, bool]) -> deque[float]:
        requested_at = self._requested_at.setdefault(key, deque())
        self._requested_at.move_to_end(key)
        if len(self._requested_at) > MAX_REMEMBERED_GUESTS:
            self._requested_at.popitem(last=False)
        while requested_at and self._clock() - requested_at[0] >= WINDOW_SECONDS:
            requested_at.popleft()
        return requested_at
