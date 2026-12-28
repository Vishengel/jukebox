from enum import StrEnum


class DuplicateReason(StrEnum):
    IN_QUEUE = "in_queue"
    PLAYED_RECENTLY = "played_recently"


class JukeboxError(Exception):
    pass


class DuplicateSongError(JukeboxError):
    def __init__(self, song_name: str, reason: DuplicateReason) -> None:
        super().__init__(f"{song_name!r} was already added ({reason.value})")
        self.reason = reason


class QueueFullError(JukeboxError):
    pass


class UnknownEntryError(JukeboxError):
    """The song left the queue in the meantime, e.g. because it started or someone else removed it."""


class NoPlaylistError(JukeboxError):
    pass


class SpeakerNotFoundError(JukeboxError):
    pass


class SearchPausedError(JukeboxError):
    def __init__(self, retry_after: float) -> None:
        super().__init__(f"Searching is paused for {retry_after:.0f} s, so Spotify keeps playing")
        self.retry_after = retry_after
