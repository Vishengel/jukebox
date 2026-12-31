import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from threading import Event, RLock, Thread

from selecta import Device, ProviderError, RateLimitedError
from selecta.spotify import SpotifyPlayer

from jukebox.exceptions import NoPlaylistError, SpeakerNotFoundError
from jukebox.models import BasePlaylist, QueueEntry, Song
from jukebox.party import Party

logger = logging.getLogger(__name__)

TICK_SECONDS: float = 1.0
HAND_OVER_MS: int = 20_000  # How long before the end of a song Spotify gets the next one
QUEUE_SETTLE_SECONDS: float = 1.5  # A skip right after queueing a song can still miss that song
SPEAKER_REPORT_SECONDS: float = 12.0  # The TV page reports at least every 5 s
POLL_SECONDS: float = 5.0  # Without the TV page: how often Spotify is asked what plays
RETRY_SECONDS: float = 4.0
RECOVER_AFTER_SECONDS: float = 8.0  # How long the TV page may be idle while the music should play
MIN_REWIND_MS: int = 10_000
N_DEFAULT_SONG_REPEATS: int = 50  # Hours of it, so it goes on even if Spotify wouldn't repeat it


@dataclass(frozen=True)
class Observation:
    """What played at a moment, as told by the TV page or by Spotify itself."""

    song: Song | None
    is_playing: bool
    progress_ms: int
    observed_at: float


class Conductor:
    """
    Keeps the music going. The host's playlist plays on Spotify, which does the transitions itself; shortly before the
    end of a song, the first song of the guests' queue goes into Spotify's own queue, which plays before the playlist.
    Without a playlist, the host's default song takes its place.
    """

    def __init__(
        self,
        player: SpotifyPlayer,
        party: Party,
        own_speaker_name: str,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """:param own_speaker_name: The speaker that the TV page itself is."""
        self._player = player
        self._party = party
        self._own_speaker_name = own_speaker_name
        self._clock = clock
        self._sleep = sleep
        self._command_lock = RLock()  # One command to Spotify at a time
        self._stop_event = Event()

        self.upcoming_songs: list[Song] = []  # Of the playlist, for the TV while the queue is empty
        self.problem: str | None = None  # For the admin page
        self._observation: Observation | None = None
        self._own_device_id: str | None = None
        self._speaker_reported_at: float | None = None
        self._own_speaker_idle_since: float | None = None
        self._n_recoveries: int = 0
        self._followed: Observation | None = None  # The last observation that _follow_song handled
        self._next_poll_at: float = 0.0
        self._next_command_at: float = 0.0
        self._is_upcoming_outdated = True

    # What the pages ask for

    @property
    def speaker_name(self) -> str:
        return self._party.get_state().speaker_name or self._own_speaker_name

    @property
    def has_own_speaker(self) -> bool:
        """Whether the TV page is there as a speaker."""
        reported_at = self._speaker_reported_at
        return reported_at is not None and self._clock() - reported_at < SPEAKER_REPORT_SECONDS

    def get_now_playing(self) -> Observation | None:
        """Get what plays now, with the progress brought up to this moment."""
        observation = self._observation
        if observation is None or observation.song is None:
            return None
        return Observation(
            song=observation.song,
            is_playing=observation.is_playing,
            progress_ms=self._get_progress_ms(observation),
            observed_at=self._clock(),
        )

    def fetch_speakers(self) -> list[Device]:
        return self._player.fetch_devices()

    def start(self) -> None:
        with self._command_lock:
            self._start_base()

    def skip(self) -> None:
        with self._command_lock:
            device_id = self._find_device_id()
            state = self._party.get_state()
            if state.is_playlist_switch_pending and state.next_up is None and not state.queue:
                self._start_base()  # A skip would first play a song of the previous playlist
                return
            if state.next_up is None and self._hand_over():
                self._sleep(QUEUE_SETTLE_SECONDS)
            self._player.skip(device_id)

    def pause(self) -> None:
        with self._command_lock:
            self._player.pause(self._find_device_id())
            with self._party.change() as state:
                state.is_paused = True

    def resume(self) -> None:
        with self._command_lock:
            self._player.resume(self._find_device_id())
            with self._party.change() as state:
                state.is_paused = False

    def set_playlist(self, playlist: BasePlaylist) -> None:
        """Switch the host's playlist. The guests' songs that play now or are in the queue go first."""
        with self._party.change() as state:
            state.playlist = playlist
            state.is_playlist_switch_pending = state.is_on

    def clear_playlist(self) -> None:
        """Go on with the default song, after the guests' songs."""
        with self._party.change() as state:
            if state.default_song is None:
                raise NoPlaylistError("Pick a default song first, or there is nothing left to play")
            state.is_playlist_switch_pending = state.is_on and state.playlist is not None
            state.playlist = None

    def set_default_song(self, song: Song | None) -> None:
        with self._party.change() as state:
            if song is None and state.playlist is None:
                raise NoPlaylistError("Pick a playlist first, or there is nothing left to play")
            state.default_song = song
            if state.playlist is None:
                state.is_playlist_switch_pending = state.is_on

    def set_speaker(self, speaker_name: str) -> None:
        with self._command_lock:
            with self._party.change() as state:
                previous_speaker_name, state.speaker_name = state.speaker_name, speaker_name
                is_on = state.is_on
            if not is_on:
                return
            try:
                self._player.transfer_playback(self._find_device_id())
            except (ProviderError, SpeakerNotFoundError):
                with self._party.change() as state:
                    state.speaker_name = previous_speaker_name
                raise
            self._observation = None
            self._next_poll_at = 0.0

    # What the TV page tells

    def on_speaker_report(
        self, device_id: str, song: Song | None, is_playing: bool, progress_ms: int, is_active: bool
    ) -> None:
        """:param is_active: Whether Spotify plays on the TV page, or paused there, and not on another device."""
        now = self._clock()
        self._own_device_id = device_id
        self._speaker_reported_at = now
        if self.speaker_name != self._own_speaker_name:
            return
        if is_active:
            self._own_speaker_idle_since = None
            self._n_recoveries = 0
            self._observation = Observation(song, is_playing, progress_ms, now)
        elif self._own_speaker_idle_since is None:
            self._own_speaker_idle_since = now

    # The loop

    def run_in_background(self) -> None:
        Thread(target=self._run, daemon=True, name="conductor").start()

    def stop(self) -> None:
        self._stop_event.set()

    def _run(self) -> None:
        while not self._stop_event.wait(TICK_SECONDS):
            try:
                self.tick()
            except Exception:
                # The music must go on: the next second may well work
                logger.exception("The conductor stumbled")

    def tick(self) -> None:
        with self._command_lock:
            if not self._party.get_state().is_on or self._clock() < self._next_command_at:
                return
            try:
                self._conduct()
            except (ProviderError, SpeakerNotFoundError) as e:
                retry_after = (e.retry_after if isinstance(e, RateLimitedError) else None) or RETRY_SECONDS
                logger.warning("Spotify trouble, trying again in %s s: %s", retry_after, e)
                self.problem = str(e)
                self._next_command_at = self._clock() + retry_after
            else:
                self.problem = None

    def _conduct(self) -> None:
        self._poll_if_needed()
        if self._is_own_speaker_lost():
            self._recover()
            return
        observation = self._observation
        if observation is None or observation.song is None:
            return
        self._follow_song(observation)
        state = self._party.get_state()
        if state.is_playlist_switch_pending and state.current is None:
            self._start_base()
            return
        if observation.is_playing and state.next_up is None and state.queue and self._is_song_ending(observation):
            self._hand_over()
        if self._is_upcoming_outdated:
            self._refresh_upcoming()

    def _poll_if_needed(self) -> None:
        is_told_by_page = self.has_own_speaker and self.speaker_name == self._own_speaker_name
        if is_told_by_page or self._clock() < self._next_poll_at:
            return
        self._next_poll_at = self._clock() + POLL_SECONDS
        playback = self._player.fetch_playback_state()
        if playback is None:
            self._observation = None
            return
        song = Song.from_track(playback.track) if playback.track else None
        self._observation = Observation(song, playback.is_playing, playback.progress_ms or 0, self._clock())

    def _is_own_speaker_lost(self) -> bool:
        idle_since = self._own_speaker_idle_since
        return (
            self.has_own_speaker
            and self.speaker_name == self._own_speaker_name
            and idle_since is not None
            and self._clock() - idle_since > RECOVER_AFTER_SECONDS
            and not self._party.get_state().is_paused
        )

    def _recover(self) -> None:
        # E.g. after the TV's browser started again: it is a new device, on which nothing plays yet
        logger.warning("The TV page is idle, bringing the music back to it")
        self._own_speaker_idle_since = self._clock()
        self._n_recoveries += 1
        if self._n_recoveries == 1:
            try:
                self._player.transfer_playback(self._find_device_id())
                return
            except ProviderError as e:
                logger.warning("Could not go on where the music was: %s", e)
        self._start_base()

    def _follow_song(self, observation: Observation) -> None:
        song, previous = observation.song, self._followed
        self._followed = observation
        if song is None:
            return
        if previous is None or previous.song is None:
            # The first look after a start of the app: the guest's song may still be playing
            current = self._party.get_state().current
            has_started = current is None or not current.song.is_same_as(song)
        else:
            next_up = self._party.get_state().next_up
            is_next_up = next_up is not None and next_up.song.is_same_as(song)
            is_rewound = observation.progress_ms < previous.progress_ms - MIN_REWIND_MS
            # The same song twice in a row only shows by its progress
            has_started = song.uri != previous.song.uri or (is_next_up and is_rewound)
        if has_started:
            logger.info("Now playing %s", song.name)
            self._party.on_song_started(song)
            self._is_upcoming_outdated = True

    def _is_song_ending(self, observation: Observation) -> bool:
        song = observation.song
        if song is None or song.duration_ms is None:
            return False
        return song.duration_ms - self._get_progress_ms(observation) <= HAND_OVER_MS

    def _hand_over(self) -> QueueEntry | None:
        device_id = self._find_device_id()
        entry = self._party.take_next()
        if entry is None:
            return None
        try:
            self._player.add_to_queue(entry.song.ref, device_id)
        except ProviderError:
            if not self._has_spotify_queued(entry.song):
                self._party.give_back_next()
                raise
        logger.info("Gave %s to Spotify", entry.song.name)
        return entry

    def _has_spotify_queued(self, song: Song) -> bool:
        """Whether Spotify got the song after all, when only its answer was lost. Otherwise it would play twice."""
        try:
            upcoming = self._player.fetch_upcoming_tracks()
        except ProviderError:
            return False
        return bool(upcoming) and Song.from_track(upcoming[0]).is_same_as(song)

    def _refresh_upcoming(self) -> None:
        self.upcoming_songs = [Song.from_track(track) for track in self._player.fetch_upcoming_tracks()]
        self._is_upcoming_outdated = False

    def _start_base(self) -> None:
        """Start what plays under the guests' songs: the host's playlist, or else the default song."""
        state = self._party.get_state()
        playlist, default_song = state.playlist, state.default_song
        if playlist is None and default_song is None:
            raise NoPlaylistError("Pick a playlist or a default song first")
        device_id = self._find_device_id()
        if playlist:
            position = random.randrange(playlist.n_tracks) if playlist.n_tracks else 0
            self._player.play_playlist(playlist.ref, device_id, position=position)
        elif default_song:
            self._player.play_tracks([default_song.ref] * N_DEFAULT_SONG_REPEATS, device_id)
        with self._party.change() as state:
            state.is_on = True
            state.is_paused = False
            state.is_playlist_switch_pending = False
        self._own_speaker_idle_since = None
        self._is_upcoming_outdated = True
        # Only now, as Spotify refuses these on a device that isn't active yet
        self._sleep(QUEUE_SETTLE_SECONDS)
        try:
            self._player.set_shuffle(True, device_id)
            self._player.set_repeat_playlist(True, device_id)
        except ProviderError as e:
            logger.warning("The music plays, but not shuffled or repeated: %s", e)

    def _find_device_id(self) -> str:
        speaker_name = self.speaker_name
        if speaker_name == self._own_speaker_name and self.has_own_speaker and self._own_device_id:
            return self._own_device_id
        devices = self._player.fetch_devices()
        device = next((device for device in devices if device.name == speaker_name), None)
        if device is None:
            found = ", ".join(device.name for device in devices) or "none"
            raise SpeakerNotFoundError(f"Speaker {speaker_name!r} is not there. Speakers found: {found}")
        return device.id

    def _get_progress_ms(self, observation: Observation) -> int:
        if not observation.is_playing:
            return observation.progress_ms
        return observation.progress_ms + round((self._clock() - observation.observed_at) * 1000)
