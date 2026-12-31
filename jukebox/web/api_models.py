from datetime import datetime

from pydantic import BaseModel, Field

from jukebox.exceptions import DuplicateReason
from jukebox.models import MAX_GUEST_NAME_LENGTH, BasePlaylist, QueueEntry, RequestedSong, Song


class NowPlaying(BaseModel):
    song: Song
    guest: str | None  # None for a song of the host's playlist
    is_playing: bool
    progress_ms: int


class PartyView(BaseModel):
    """What everyone at the party may see."""

    now_playing: NowPlaying | None
    next_up: QueueEntry | None  # Can't be moved or removed any more
    queue: list[QueueEntry]
    upcoming_songs: list[Song]  # Of the host's playlist
    playlist_name: str | None


class AdminView(PartyView):
    started_at: datetime  # Of the app, so the TV page knows when it was updated
    is_on: bool
    is_paused: bool
    playlist: BasePlaylist | None
    default_song: Song | None
    is_playlist_switch_pending: bool
    speaker_name: str
    has_own_speaker: bool
    is_logged_in: bool
    problem: str | None


class PlaylistView(BasePlaylist):
    owner_name: str | None
    is_own: bool | None


class AddSongRequest(BaseModel):
    song: RequestedSong
    guest: str = Field(min_length=1, max_length=MAX_GUEST_NAME_LENGTH)
    is_confirmed: bool = False  # Whether the guest wants the song although it was added before


class MoveSongRequest(BaseModel):
    position: int = Field(ge=0)


class DuplicateWarning(BaseModel):
    detail: str
    reason: DuplicateReason


class SpeakerRequest(BaseModel):
    name: str


class SpeakerView(BaseModel):
    name: str
    is_active: bool


class SpeakerReport(BaseModel):
    """What the TV page, which is a Spotify speaker, plays."""

    device_id: str
    song: Song | None = None
    is_playing: bool = False
    progress_ms: int = Field(default=0, ge=0)
    is_active: bool


class PlayerToken(BaseModel):
    access_token: str
