from datetime import datetime
from typing import Self
from uuid import uuid4

from pydantic import BaseModel, Field
from selecta import ProviderRef, Track

MAX_GUEST_NAME_LENGTH: int = 20
SPOTIFY_TRACK_URI_PATTERN: str = r"^spotify:track:[0-9A-Za-z]{22}$"
SPOTIFY_IMAGE_URL_PATTERN: str = r"^https://[a-z0-9.-]+\.(scdn\.co|spotifycdn\.com)/[\w/-]+$"


class Song(BaseModel):
    uri: str
    name: str
    artists: list[str]
    image_url: str | None = None
    duration_ms: int | None = None

    @classmethod
    def from_track(cls, track: Track) -> Self:
        return cls(
            uri=track.ref.native_id,
            name=track.name,
            artists=[artist.name for artist in track.artists],
            image_url=track.image_url,
            duration_ms=track.duration_ms,
        )

    @property
    def ref(self) -> ProviderRef:
        return ProviderRef(provider="spotify", native_id=self.uri)

    def is_same_as(self, other: "Song") -> bool:
        # Spotify may play another release of the same song, which has a uri of its own
        return self.uri == other.uri or (self.name == other.name and self.artists[:1] == other.artists[:1])


class RequestedSong(Song):
    """A song as sent by a phone, so with nothing in it that could harm the other pages."""

    uri: str = Field(pattern=SPOTIFY_TRACK_URI_PATTERN)
    name: str = Field(max_length=300)
    artists: list[str] = Field(max_length=50)
    image_url: str | None = Field(default=None, pattern=SPOTIFY_IMAGE_URL_PATTERN)
    duration_ms: int | None = Field(default=None, ge=0)


class QueueEntry(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex[:12])
    song: Song
    guest: str


class PlayedSong(BaseModel):
    song: Song
    started_at: datetime


class BasePlaylist(BaseModel):
    """The host's playlist, which plays when no guest added a song."""

    uri: str = Field(pattern=r"^spotify:playlist:[0-9A-Za-z]+$")
    name: str
    n_tracks: int | None = None

    @property
    def ref(self) -> ProviderRef:
        return ProviderRef(provider="spotify", native_id=self.uri)


class PartyState(BaseModel):
    queue: list[QueueEntry] = []
    # The guest's song that Spotify already has in its own queue, where nobody can take it out again
    next_up: QueueEntry | None = None
    n_songs_since_next_up: int = 0
    current: QueueEntry | None = None  # None while a song of the host's playlist plays
    played: list[PlayedSong] = []
    playlist: BasePlaylist | None = None
    default_song: Song | None = None  # Plays over and over when there is no playlist either
    is_playlist_switch_pending: bool = False
    is_on: bool = False
    is_paused: bool = False
    speaker_name: str | None = None
