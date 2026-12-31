from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import segno
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from selecta import MusicProvider, ProviderError
from selecta.spotify import SpotifyClient

from jukebox.conductor import Conductor
from jukebox.config import Config
from jukebox.exceptions import (
    DuplicateSongError,
    JukeboxError,
    NoPlaylistError,
    QueueFullError,
    SearchPausedError,
    SpeakerNotFoundError,
    UnknownEntryError,
)
from jukebox.models import BasePlaylist, QueueEntry, RequestedSong, Song
from jukebox.party import Party
from jukebox.song_search import SongSearch
from jukebox.web.access import HEALTH_PATH, is_allowed, is_from_this_machine
from jukebox.web.api_models import (
    AddSongRequest,
    AdminView,
    DuplicateWarning,
    MoveSongRequest,
    NowPlaying,
    PartyView,
    PlayerToken,
    PlaylistView,
    SpeakerReport,
    SpeakerRequest,
    SpeakerView,
)
from jukebox.web.assets import NO_CACHE_HEADERS, Assets

STATIC_PATH = Path(__file__).parent / "static"
STARTED_AT = datetime.now(UTC)
MAX_UPCOMING_SONGS: int = 12
STATUS_PER_ERROR: dict[type[JukeboxError], int] = {
    DuplicateSongError: 409,
    NoPlaylistError: 409,
    QueueFullError: 409,
    SearchPausedError: 503,
    SpeakerNotFoundError: 409,
    UnknownEntryError: 404,
}


@dataclass(frozen=True)
class Services:
    client: SpotifyClient
    provider: MusicProvider
    party: Party
    conductor: Conductor
    song_search: SongSearch


def create_app(config: Config, services: Services) -> FastAPI:
    party, conductor = services.party, services.conductor

    @asynccontextmanager
    async def run_conductor(_app: FastAPI) -> AsyncIterator[None]:
        conductor.run_in_background()
        yield
        conductor.stop()

    app = FastAPI(title="jukebox", lifespan=run_conductor, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def check_access(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        if not is_allowed(request, config.guest_key.get_secret_value(), config.home_network):
            return JSONResponse({"detail": "Open this page on the home network or through Tailscale"}, status_code=403)
        return await call_next(request)

    _add_exception_handlers(app)

    def get_party_view() -> PartyView:
        state = party.get_state()
        now = conductor.get_now_playing()
        now_playing, current, next_up = None, state.current, state.next_up
        if now and now.song:
            if next_up and next_up.song.is_same_as(now.song) and not (current and current.song.is_same_as(now.song)):
                current, next_up = next_up, None  # It just started, the conductor sees that within a second
            is_guest_song = current is not None and current.song.is_same_as(now.song)
            now_playing = NowPlaying(
                song=now.song,
                guest=current.guest if current and is_guest_song else None,
                is_playing=now.is_playing,
                progress_ms=now.progress_ms,
            )
        # While a switch waits for the guests' songs, those are still of the previous playlist
        has_upcoming_songs = state.playlist is not None and not state.is_playlist_switch_pending
        return PartyView(
            now_playing=now_playing,
            next_up=next_up,
            queue=state.queue,
            upcoming_songs=conductor.upcoming_songs[:MAX_UPCOMING_SONGS] if has_upcoming_songs else [],
            playlist_name=state.playlist.name if state.playlist else None,
        )

    # For guests

    @app.get("/api/party/state")
    def get_party() -> PartyView:
        return get_party_view()

    @app.get("/api/party/search")
    def search_songs(q: Annotated[str, Query(min_length=2, max_length=100)]) -> list[Song]:
        return services.song_search.search(q)

    @app.post("/api/party/queue", status_code=201)
    def add_song(request: AddSongRequest) -> QueueEntry:
        return party.add(request.song, request.guest, request.is_confirmed)

    @app.delete("/api/party/queue/{entry_id}", status_code=204)
    def remove_song(entry_id: str) -> None:
        party.remove(entry_id)

    @app.post("/api/party/queue/{entry_id}/move", status_code=204)
    def move_song(entry_id: str, request: MoveSongRequest) -> None:
        party.move(entry_id, request.position)

    # For the host

    @app.get("/api/admin/state")
    def get_admin_state() -> AdminView:
        state = party.get_state()
        return AdminView(
            **get_party_view().model_dump(),
            started_at=STARTED_AT,
            is_on=state.is_on,
            is_paused=state.is_paused,
            playlist=state.playlist,
            default_song=state.default_song,
            is_playlist_switch_pending=state.is_playlist_switch_pending,
            speaker_name=conductor.speaker_name,
            has_own_speaker=conductor.has_own_speaker,
            is_logged_in=services.client.is_logged_in(),
            problem=conductor.problem,
        )

    @app.post("/api/admin/start", status_code=204)
    def start() -> None:
        conductor.start()

    @app.post("/api/admin/skip", status_code=204)
    def skip() -> None:
        conductor.skip()

    @app.post("/api/admin/pause", status_code=204)
    def pause() -> None:
        conductor.pause()

    @app.post("/api/admin/resume", status_code=204)
    def resume() -> None:
        conductor.resume()

    @app.get("/api/admin/playlists")
    def get_playlists() -> list[PlaylistView]:
        """Get the playlists with songs in them, in the order of the Spotify app."""
        return [
            PlaylistView(
                uri=playlist.ref.native_id,
                name=playlist.name.strip() or "Untitled",
                n_tracks=playlist.n_tracks,
                owner_name=playlist.owner_name,
                is_own=playlist.is_own,
            )
            for playlist in services.provider.fetch_user_playlists()
            if playlist.n_tracks != 0
        ]

    @app.put("/api/admin/playlist", status_code=204)
    def set_playlist(playlist: BasePlaylist) -> None:
        conductor.set_playlist(playlist)

    @app.delete("/api/admin/playlist", status_code=204)
    def clear_playlist() -> None:
        conductor.clear_playlist()

    @app.put("/api/admin/default-song", status_code=204)
    def set_default_song(song: RequestedSong) -> None:
        conductor.set_default_song(song)

    @app.delete("/api/admin/default-song", status_code=204)
    def clear_default_song() -> None:
        conductor.set_default_song(None)

    @app.get("/api/admin/speakers")
    def get_speakers() -> list[SpeakerView]:
        return [SpeakerView(name=speaker.name, is_active=speaker.is_active) for speaker in conductor.fetch_speakers()]

    @app.put("/api/admin/speaker", status_code=204)
    def set_speaker(request: SpeakerRequest) -> None:
        conductor.set_speaker(request.name)

    @app.get("/api/admin/qr.svg")
    def get_qr_code() -> Response:
        qr_code = segno.make(config.guest_link, error="m")
        svg = qr_code.svg_inline(scale=1, border=0, dark="#2A0F18", omitsize=True)
        return Response(svg.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1), media_type="image/svg+xml")

    # For the TV page, only on the machine itself: the token can play on and read the whole account

    @app.get("/api/speaker/token")
    def get_player_token(request: Request) -> PlayerToken:
        _require_this_machine(request)
        return PlayerToken(access_token=services.client.fetch_access_token())

    @app.post("/api/speaker/report", status_code=204)
    def report_playback(request: Request, report: SpeakerReport) -> None:
        _require_this_machine(request)
        conductor.on_speaker_report(
            device_id=report.device_id,
            song=report.song,
            is_playing=report.is_playing,
            progress_ms=report.progress_ms,
            is_active=report.is_active,
        )

    @app.get(HEALTH_PATH)
    def get_health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/tv")
    def get_tv_page() -> FileResponse:
        return FileResponse(STATIC_PATH / "host" / "tv.html", headers=NO_CACHE_HEADERS)

    @app.get("/")
    def get_admin_page() -> FileResponse:
        return FileResponse(STATIC_PATH / "host" / "admin.html", headers=NO_CACHE_HEADERS)

    app.mount("/assets", Assets(directory=STATIC_PATH), name="assets")
    return app


def _require_this_machine(request: Request) -> None:
    if not is_from_this_machine(request):
        raise HTTPException(status_code=403, detail="Only the TV page on the machine itself is a speaker")


def _add_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DuplicateSongError)
    def handle_duplicate(_request: Request, error: DuplicateSongError) -> JSONResponse:
        warning = DuplicateWarning(detail=str(error), reason=error.reason)
        return JSONResponse(warning.model_dump(), status_code=STATUS_PER_ERROR[DuplicateSongError])

    @app.exception_handler(JukeboxError)
    def handle_jukebox_error(_request: Request, error: JukeboxError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=STATUS_PER_ERROR.get(type(error), 500))

    @app.exception_handler(ProviderError)
    def handle_provider_error(_request: Request, error: ProviderError) -> JSONResponse:
        # Not 401 for a missing Spotify login: on the guests' page that means that their code is wrong
        return JSONResponse({"detail": str(error)}, status_code=502)
