import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import RLock

from jukebox.exceptions import DuplicateReason, DuplicateSongError, QueueFullError, UnknownEntryError
from jukebox.models import PartyState, PlayedSong, QueueEntry, Song

logger = logging.getLogger(__name__)

MAX_QUEUE_LENGTH: int = 200
RECENTLY_PLAYED = timedelta(hours=2)
# Spotify may first play a song that was in its queue already; after this many, ours isn't coming
MAX_SONGS_BEFORE_NEXT_UP: int = 2


class Party:
    """The queue and what played, kept in a file so a restart goes on where it was."""

    def __init__(self, state_path: Path) -> None:
        self._state_path = state_path
        self._lock = RLock()
        self._state = self._load()

    def get_state(self) -> PartyState:
        with self._lock:
            return self._state.model_copy(deep=True)

    @contextmanager
    def change(self) -> Iterator[PartyState]:
        """Change the state and save it. Never call Spotify in here: everyone waits for it."""
        with self._lock:
            yield self._state
            self._save()

    def add(self, song: Song, guest: str, is_confirmed: bool) -> QueueEntry:
        with self.change() as state:
            if len(state.queue) >= MAX_QUEUE_LENGTH:
                raise QueueFullError(f"The queue is full with {MAX_QUEUE_LENGTH} songs")
            if not is_confirmed and (reason := self._find_duplicate(state, song)):
                raise DuplicateSongError(song.name, reason)
            entry = QueueEntry(song=song, guest=guest)
            state.queue.append(entry)
        logger.info("A guest added %s", song.name)  # Without the name: guests read that it isn't kept
        return entry

    def remove(self, entry_id: str) -> None:
        with self.change() as state:
            state.queue.remove(self._get_entry(state, entry_id))

    def move(self, entry_id: str, position: int) -> None:
        """:param position: The new place in the queue, counted from 0. Past the end means last."""
        with self.change() as state:
            entry = self._get_entry(state, entry_id)
            state.queue.remove(entry)
            state.queue.insert(position, entry)

    def take_next(self) -> QueueEntry | None:
        """Lock the first song of the queue, to give it to Spotify."""
        with self.change() as state:
            if state.next_up or not state.queue:
                return None
            state.next_up = state.queue.pop(0)
            state.n_songs_since_next_up = 0
            return state.next_up

    def give_back_next(self) -> None:
        with self.change() as state:
            if state.next_up:
                state.queue.insert(0, state.next_up)
                state.next_up = None

    def on_song_started(self, song: Song) -> None:
        now = datetime.now(UTC)
        with self.change() as state:
            if state.next_up and state.next_up.song.is_same_as(song):
                state.current, state.next_up = state.next_up, None
            else:
                state.current = None
                state.n_songs_since_next_up += 1
            state.played = [played for played in state.played if now - played.started_at < RECENTLY_PLAYED]
            state.played.append(PlayedSong(song=song, started_at=now))
            is_lost = state.next_up is not None and state.n_songs_since_next_up >= MAX_SONGS_BEFORE_NEXT_UP
        if is_lost:
            logger.warning("Spotify didn't play the song it was given, so it goes back to the front of the queue")
            self.give_back_next()

    @staticmethod
    def _find_duplicate(state: PartyState, song: Song) -> DuplicateReason | None:
        waiting = [entry.song for entry in (*state.queue, state.next_up, state.current) if entry]
        if any(waiting_song.is_same_as(song) for waiting_song in waiting):
            return DuplicateReason.IN_QUEUE
        now = datetime.now(UTC)
        recent = [played.song for played in state.played if now - played.started_at < RECENTLY_PLAYED]
        if any(played_song.is_same_as(song) for played_song in recent):
            return DuplicateReason.PLAYED_RECENTLY
        return None

    @staticmethod
    def _get_entry(state: PartyState, entry_id: str) -> QueueEntry:
        entry = next((entry for entry in state.queue if entry.id == entry_id), None)
        if entry is None:
            raise UnknownEntryError(f"Song {entry_id!r} is no longer in the queue")
        return entry

    def _load(self) -> PartyState:
        if not self._state_path.exists():
            return PartyState()
        return PartyState.model_validate_json(self._state_path.read_text(encoding="utf-8"))

    def _save(self) -> None:
        # Written next to it and then swapped, so a power cut never leaves half a file
        temporary_path = self._state_path.with_suffix(".tmp")
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path.write_text(self._state.model_dump_json(indent=2), encoding="utf-8")
        temporary_path.replace(self._state_path)
