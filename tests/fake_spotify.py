import random

from selecta import Device, PlaybackState, ProviderError, ProviderRef, Track

SPEAKER = Device(id="tv", name="Woonkamer", is_active=True)
SONG_SECONDS: float = 180.0


def make_uri(number: int) -> str:
    return f"spotify:track:{number:022d}"


def make_track(number: int) -> Track:
    return Track(
        ref=ProviderRef(provider="spotify", native_id=make_uri(number)),
        name=f"Song {number}",
        artists=(),
        duration_ms=round(SONG_SECONDS * 1000),
    )


class FakeSpotify:
    """Plays like Spotify, on a clock of its own: first its queue, then the playlist, which repeats."""

    def __init__(self) -> None:
        self.now = 0.0
        self.playlist = [make_track(number) for number in range(1000, 1020)]
        self.queue: list[Track] = []
        self.current: Track | None = None
        self.started_at = 0.0
        self.paused_at: float | None = None
        self.history: list[int] = []
        self.queue_error: ProviderError | None = None
        self.is_queue_error_after_success = False
        self.devices = [SPEAKER]
        self.n_transfers = 0
        self._playlist_position = 0
        self._context = self.playlist  # What plays when the queue is empty

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        while self.current and self.paused_at is None and self.now - self.started_at >= SONG_SECONDS:
            self._play_next(self.started_at + SONG_SECONDS)

    def _play_next(self, started_at: float) -> None:
        if self.queue:
            self.current = self.queue.pop(0)
        else:
            self.current = self._context[self._playlist_position % len(self._context)]
            self._playlist_position += 1
        self.started_at = started_at
        self.history.append(int(self.current.ref.native_id.rsplit(":")[-1]))

    def fetch_devices(self) -> list[Device]:
        return self.devices

    def fetch_playback_state(self) -> PlaybackState | None:
        if self.current is None:
            return None
        progress_seconds = (self.paused_at or self.now) - self.started_at
        return PlaybackState(self.paused_at is None, SPEAKER, self.current, round(progress_seconds * 1000))

    def fetch_upcoming_tracks(self) -> list[Track]:
        return [*self.queue, *self._context[self._playlist_position :]]

    def play_playlist(self, playlist: ProviderRef, device_id: str, position: int = 0) -> None:
        assert playlist.native_id.startswith("spotify:playlist:") and device_id
        self._play_context(self.playlist, position)

    def play_tracks(self, tracks: list[ProviderRef], device_id: str) -> None:
        assert device_id
        self._play_context([make_track(int(track.native_id.rsplit(":")[-1])) for track in tracks], position=0)

    def _play_context(self, context: list[Track], position: int) -> None:
        self._context = context
        self._playlist_position = position + 1
        self.paused_at = None
        self.current = context[position]
        self.started_at = self.now
        self.history.append(int(self.current.ref.native_id.rsplit(":")[-1]))

    def transfer_playback(self, device_id: str) -> None:
        assert device_id
        self.n_transfers += 1

    def add_to_queue(self, track: ProviderRef, device_id: str) -> None:
        assert device_id
        if self.queue_error is None or self.is_queue_error_after_success:
            self.queue.append(make_track(int(track.native_id.rsplit(":")[-1])))
        if self.queue_error:
            raise self.queue_error

    def skip(self, device_id: str) -> None:
        assert device_id
        self._play_next(self.now)

    def pause(self, device_id: str) -> None:
        assert device_id
        self.paused_at = self.now

    def resume(self, device_id: str) -> None:
        assert device_id
        if self.paused_at is not None:
            self.started_at += self.now - self.paused_at
            self.paused_at = None

    def set_shuffle(self, is_on: bool, device_id: str) -> None:
        if is_on and device_id:
            random.Random(1).shuffle(self.playlist)

    def set_repeat_playlist(self, is_on: bool, device_id: str) -> None:
        assert is_on and device_id
