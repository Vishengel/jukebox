import asyncio
import random
import re
from collections import Counter
from collections.abc import Callable
from ipaddress import IPv4Network
from pathlib import Path
from typing import cast

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from pytest_assume.plugin import assume
from selecta import MusicProvider, Playlist, ProviderRef, Track
from selecta.spotify import SpotifyClient

from jukebox.conductor import Conductor
from jukebox.config import Config
from jukebox.models import BasePlaylist
from jukebox.party import Party
from jukebox.song_search import SongSearch
from jukebox.web.app import Services, create_app
from jukebox.web.guest_app import GuestConfig, create_guest_app
from tests.conftest import PLAYLIST, let_time_pass, make_song
from tests.fake_spotify import FakeSpotify, make_track

TAILSCALE_ADDRESS: str = "100.101.102.103"
HOME_ADDRESS: str = "192.168.178.20"
LAN_ADDRESS: str = "192.168.179.20"  # Such as on the guest wifi
DOCKER_ADDRESS: str = "172.20.0.2"
GUEST_KEY: str = "guest-key"
PARTY_HEADERS: dict[str, str] = {"X-Guest-Id": "phone-1"}
PARTY_PATH: str = "/party-code"


class FakeLogin:
    def is_logged_in(self) -> bool:
        return True

    def fetch_access_token(self) -> str:
        return "token"


class FakeCatalog:
    """Finds the song with the number that is searched."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self.searched_at: list[float] = []
        self._clock = clock

    def search_tracks(self, query: str, limit: int) -> list[Track]:
        self.searched_at.append(self._clock())
        number = int(query.split()[-1])
        return [make_track(number + offset) for offset in range(limit)]

    def fetch_user_playlists(self) -> list[Playlist]:
        rows = [("abc", "Zwoar", 5, True), ("def", " ", 3, False), ("ghi", "Leeg", 0, True)]
        return [
            Playlist(ProviderRef("spotify", f"spotify:playlist:{uri}"), name, n_tracks, "Jelle", is_own)
            for uri, name, n_tracks, is_own in rows
        ]


@pytest.fixture
def catalog(spotify: FakeSpotify) -> FakeCatalog:
    return FakeCatalog(spotify.clock)


@pytest.fixture
def app(tmp_path: Path, spotify: FakeSpotify, party: Party, conductor: Conductor, catalog: FakeCatalog) -> FastAPI:
    config = Config(
        spotipy_client_id="",
        spotipy_client_secret=SecretStr(""),
        spotipy_redirect_uri="",
        guest_key=SecretStr(GUEST_KEY),
        party_code=SecretStr("party-code"),
        guest_url="https://party.example",
        home_network=IPv4Network("192.168.178.0/24"),
        data_path=tmp_path,
    )
    provider = cast(MusicProvider, catalog)
    search = SongSearch(provider, clock=spotify.clock)
    return create_app(config, Services(cast(SpotifyClient, FakeLogin()), provider, party, conductor, search))


@pytest.fixture
def guest_app(app: FastAPI, spotify: FakeSpotify) -> FastAPI:
    config = GuestConfig(
        party_code=SecretStr("party-code"), guest_key=SecretStr(GUEST_KEY), jukebox_url="http://jukebox"
    )
    transport = httpx.ASGITransport(app, client=(DOCKER_ADDRESS, 1))
    return create_guest_app(config, transport=transport, clock=spotify.clock)


def make_client(app: FastAPI, address: str) -> TestClient:
    return TestClient(app, client=(address, 1))


def make_add_request(number: int, is_confirmed: bool = False) -> dict[str, object]:
    return {"song": make_song(number).model_dump(), "guest": "Noor", "is_confirmed": is_confirmed}


@pytest.mark.parametrize(
    ("address", "path", "headers", "expected"),
    [
        ("127.0.0.1", "/api/admin/state", {}, 200),
        ("127.0.0.1", "/api/speaker/token", {}, 200),
        ("127.0.0.1", "/api/admin/state", {"X-Forwarded-For": "203.0.113.5"}, 403),
        (TAILSCALE_ADDRESS, "/api/admin/state", {}, 200),
        (TAILSCALE_ADDRESS, "/api/speaker/token", {}, 403),
        (TAILSCALE_ADDRESS, "/api/admin/state", {"Origin": "https://evil.example"}, 403),
        (HOME_ADDRESS, "/", {"Host": "raspberrypi:4570"}, 200),
        (HOME_ADDRESS, "/api/admin/state", {"Host": "raspberrypi:4570", "Origin": "http://raspberrypi:4570"}, 200),
        (HOME_ADDRESS, "/api/admin/state", {"Host": "192.168.178.2:4570"}, 200),
        (HOME_ADDRESS, "/api/admin/state", {"Host": "raspberrypi:4570", "Origin": "https://evil.example"}, 403),
        (HOME_ADDRESS, "/api/admin/state", {"Host": "raspberrypi:4570", "Origin": "null"}, 403),
        (HOME_ADDRESS, "/api/admin/state", {"Host": "evil.example:4570", "Origin": "http://evil.example:4570"}, 403),
        (HOME_ADDRESS, "/api/admin/state", {"Host": "raspberrypi:4570", "X-Forwarded-For": "203.0.113.5"}, 403),
        (HOME_ADDRESS, "/api/speaker/token", {"Host": "raspberrypi:4570"}, 403),
        (LAN_ADDRESS, "/health", {}, 200),
        (LAN_ADDRESS, "/", {}, 403),
        (LAN_ADDRESS, "/api/admin/state", {}, 403),
        (LAN_ADDRESS, "/api/party/state", {}, 403),
        (LAN_ADDRESS, "/api/admin/state", {"X-Forwarded-For": "127.0.0.1"}, 403),
        (DOCKER_ADDRESS, "/api/party/state", {"X-Guest-Key": GUEST_KEY}, 200),
        (DOCKER_ADDRESS, "/api/party/state", {"X-Guest-Key": "wrong"}, 403),
        (DOCKER_ADDRESS, "/api/admin/state", {"X-Guest-Key": GUEST_KEY}, 403),
        (DOCKER_ADDRESS, "/api/party/../admin/state", {"X-Guest-Key": GUEST_KEY}, 403),
        (DOCKER_ADDRESS, "/api/party/%2e%2e/admin/state", {"X-Guest-Key": GUEST_KEY}, 404),
    ],
)
def test_who_may_open_what(app: FastAPI, address: str, path: str, headers: dict[str, str], expected: int):
    assert make_client(app, address).get(path, headers=headers).status_code == expected


def test_guest_adds_moves_and_removes_songs(guest_app: FastAPI):
    guest = make_client(guest_app, LAN_ADDRESS)
    guest.headers.update(PARTY_HEADERS)

    added = [guest.post("/party-code/api/party/queue", json=make_add_request(number)) for number in (1, 2, 3)]
    moved = guest.post(f"/party-code/api/party/queue/{added[2].json()['id']}/move", json={"position": 0})
    removed = guest.delete(f"/party-code/api/party/queue/{added[0].json()['id']}")
    state = guest.get("/party-code/api/party/state").json()

    assume([answer.status_code for answer in (*added, moved, removed)] == [201, 201, 201, 204, 204])
    assume([entry["song"]["name"] for entry in state["queue"]] == ["Song 3", "Song 2"])
    assume(guest.delete(f"/party-code/api/party/queue/{added[0].json()['id']}").status_code == 404)


def test_duplicate_is_only_added_after_a_warning(guest_app: FastAPI):
    guest = make_client(guest_app, LAN_ADDRESS)
    guest.headers.update(PARTY_HEADERS)
    guest.post("/party-code/api/party/queue", json=make_add_request(1))

    warning = guest.post("/party-code/api/party/queue", json=make_add_request(1))
    confirmed = guest.post("/party-code/api/party/queue", json=make_add_request(1, is_confirmed=True))

    assume((warning.status_code, warning.json()["reason"]) == (409, "in_queue"))
    assume(confirmed.status_code == 201)


@pytest.mark.parametrize("path", ["/api/admin/state", "/api/speaker/token", "/tv", "/assets/host/admin.html"])
def test_guest_page_has_nothing_of_the_host(guest_app: FastAPI, path: str):
    assert make_client(guest_app, LAN_ADDRESS).get(PARTY_PATH + path, headers=PARTY_HEADERS).status_code == 404


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/"),
        ("GET", "/party-code"),
        ("GET", "/guess/"),
        ("GET", "/api/party/state"),
        ("GET", "/guess/api/party/state"),
        ("POST", "/api/party/state"),
        ("POST", "/guess/api/party/queue"),
        ("GET", "/assets/guest/party.js"),
    ],
)
def test_without_the_code_all_looks_the_same(guest_app: FastAPI, method: str, path: str):
    answer = make_client(guest_app, LAN_ADDRESS).request(method, path)

    assume((answer.status_code, answer.text) == (404, "Not Found"))
    assume(set(answer.headers) == {"content-length", "content-type"})


def test_guest_names_are_not_logged(party: Party, caplog: pytest.LogCaptureFixture):
    caplog.set_level("INFO")

    party.add(make_song(1), "Noor", is_confirmed=False)

    assume("Song 1" in caplog.text)
    assume("Noor" not in caplog.text)


@pytest.mark.parametrize(
    "changes",
    [
        {"uri": "spotify:episode:0000000000000000000001"},
        {"image_url": "https://evil.example/pixel.png"},
        {"name": "x" * 301},
    ],
)
def test_made_up_song_is_refused(guest_app: FastAPI, party: Party, changes: dict[str, str]):
    song = make_song(1).model_dump() | changes

    answer = make_client(guest_app, LAN_ADDRESS).post(
        "/party-code/api/party/queue", json={"song": song, "guest": "Noor"}, headers=PARTY_HEADERS
    )

    assume(answer.status_code == 422)
    assume(party.get_state().queue == [])


def test_one_phone_cannot_flood_the_queue(guest_app: FastAPI, spotify: FakeSpotify):
    guest = make_client(guest_app, LAN_ADDRESS)
    guest.headers.update(PARTY_HEADERS)

    statuses = Counter(guest.get("/party-code/api/party/search?q=song 1").status_code for _ in range(60))
    other = guest.get("/party-code/api/party/search?q=song 1", headers={"X-Guest-Id": "phone-2"})
    spotify.sleep(61)
    later = guest.get("/party-code/api/party/search?q=song 1")

    assume(statuses == {200: 40, 429: 20})
    assume((other.status_code, later.status_code) == (200, 200))


@pytest.mark.slow
def test_party_of_25_guests(guest_app: FastAPI, spotify: FakeSpotify, started: Conductor, catalog: FakeCatalog):
    """Each phone asks for the queue every 3 s, and adds a song every 5 minutes after typing for it 4 times."""
    n_guests, n_seconds = 25, 1200
    randomness = random.Random(1)
    statuses: Counter[tuple[str, int]] = Counter()
    added: list[int] = []

    async def act(phone: httpx.AsyncClient, second: int, guest: int) -> None:
        if (second + guest) % 3 == 0:
            answer = await phone.get("/party-code/api/party/state")
            statuses["state", answer.status_code] += 1
        seconds_into_song_choice = (second + guest * 12) % 300
        if seconds_into_song_choice in (0, 2, 4, 6):
            answer = await phone.get(f"/party-code/api/party/search?q=song {randomness.randrange(1, 900)}")
            statuses["search", answer.status_code] += 1
        if seconds_into_song_choice == 10:
            number = len(added) + 1
            answer = await phone.post("/party-code/api/party/queue", json=make_add_request(number))
            statuses["add", answer.status_code] += 1
            added.append(number)

    async def party() -> None:
        phones = [
            httpx.AsyncClient(
                transport=httpx.ASGITransport(guest_app),
                base_url="http://party",
                headers=PARTY_HEADERS | {"X-Guest-Id": f"phone-{guest}"},
            )
            for guest in range(n_guests)
        ]
        for second in range(n_seconds):
            await asyncio.gather(*(act(phone, second, guest) for guest, phone in enumerate(phones)))
            let_time_pass(spotify, started, 1)

    asyncio.run(party())

    busiest = max(sum(start <= at < start + 30 for at in catalog.searched_at) for start in range(n_seconds))
    guest_songs = [number for number in spotify.history if number < 1000]
    assume({status for (_, status) in statuses} <= {200, 201}, statuses)
    assume(statuses["add", 201] == n_guests * n_seconds // 300)
    assume(busiest <= 30)
    assume(len(guest_songs) >= n_seconds // 180 - 1)
    assume(guest_songs == added[: len(guest_songs)])


def test_speaker_page_steers_the_party(app: FastAPI, party: Party, started: Conductor):
    party.add(make_song(1), "Noor", is_confirmed=True)
    tv = make_client(app, "127.0.0.1")
    report = {"device_id": "tv", "song": make_song(1000).model_dump(), "is_playing": True, "is_active": True}

    tv.post("/api/speaker/report", json=report | {"progress_ms": 170_000})
    started.tick()
    state = tv.get("/api/admin/state").json()

    assume(state["next_up"]["guest"] == "Noor")
    assume(state["now_playing"]["song"]["name"] == "Song 1000")
    assume(state["has_own_speaker"] is True)


def test_playlists_keep_their_order_without_the_empty_ones(app: FastAPI):
    playlists = make_client(app, "127.0.0.1").get("/api/admin/playlists").json()

    assert [(playlist["name"], playlist["is_own"]) for playlist in playlists] == [("Zwoar", True), ("Untitled", False)]


def test_guest_song_that_just_started_is_shown_as_playing(app: FastAPI, party: Party, started: Conductor):
    party.add(make_song(1), "Noor", is_confirmed=True)
    started.on_speaker_report("tv", make_song(1000), is_playing=True, progress_ms=170_000, is_active=True)
    started.tick()

    started.on_speaker_report("tv", make_song(1), is_playing=True, progress_ms=0, is_active=True)
    state = make_client(app, "127.0.0.1").get("/api/admin/state").json()

    assume(state["now_playing"]["guest"] == "Noor")
    assume(state["next_up"] is None)


def test_songs_of_the_previous_playlist_are_gone_after_a_switch(
    app: FastAPI, spotify: FakeSpotify, party: Party, started: Conductor
):
    party.add(make_song(1), "Noor", is_confirmed=True)
    started.skip()
    let_time_pass(spotify, started, 3)
    host = make_client(app, "127.0.0.1")
    before = host.get("/api/admin/state").json()

    host.put("/api/admin/playlist", json={"uri": "spotify:playlist:other", "name": "Other"})
    let_time_pass(spotify, started, 3)
    after = host.get("/api/admin/state").json()

    assume(len(before["upcoming_songs"]) == 12)
    assume((after["upcoming_songs"], after["is_playlist_switch_pending"]) == ([], True))
    assume(after["now_playing"]["guest"] == "Noor")


def test_guests_see_the_playlist_but_not_who_picked_it(guest_app: FastAPI, conductor: Conductor):
    conductor.set_playlist(PLAYLIST)
    view = make_client(guest_app, LAN_ADDRESS).get(f"{PARTY_PATH}/api/party/state", headers=PARTY_HEADERS).json()
    assume(view["playlist_name"] == "NYE")
    assume("host_name" not in view)


def test_host_picks_a_default_song(app: FastAPI, guest_app: FastAPI):
    host = make_client(app, TAILSCALE_ADDRESS)
    song = make_song(1).model_dump()
    assume(host.put("/api/admin/default-song", json=song).status_code == 204)
    assume(host.get("/api/admin/state").json()["default_song"]["name"] == "Song 1")
    assume(host.delete("/api/admin/default-song").status_code == 409)  # Nothing else to play
    assume(host.put("/api/admin/default-song", json=song | {"uri": "javascript:alert()"}).status_code == 422)
    guest = make_client(guest_app, LAN_ADDRESS)
    path = f"{PARTY_PATH}/api/admin/default-song"
    assume(guest.put(path, json=song, headers=PARTY_HEADERS).status_code == 404)


def test_skip_goes_straight_to_the_new_playlist(spotify: FakeSpotify, party: Party, started: Conductor):
    party.add(make_song(1), "Noor", is_confirmed=True)
    started.skip()
    let_time_pass(spotify, started, 3)
    started.set_playlist(BasePlaylist(uri="spotify:playlist:other", name="Other"))
    n_played = len(spotify.history)

    started.skip()
    let_time_pass(spotify, started, 5)

    assume(len(spotify.history) == n_played + 1)  # No song of the previous playlist in between
    assume(not party.get_state().is_playlist_switch_pending)
    assume(party.get_state().current is None)


def test_browser_asks_for_new_files_after_an_update(app: FastAPI, guest_app: FastAPI):
    host, guest = make_client(app, "127.0.0.1"), make_client(guest_app, LAN_ADDRESS)
    pages = [host.get("/"), host.get("/tv"), guest.get("/party-code/")]
    paths = {path for page in pages for path in re.findall(r'(?:href|src)="(/?assets/[^"]+)"', page.text)}

    files = [host.get(path) if path.startswith("/") else guest.get(f"{PARTY_PATH}/{path}") for path in paths]

    assume(len(files) >= 7)
    assume({(file.status_code, file.headers["cache-control"]) for file in files} == {(200, "no-cache")})
    assume({page.headers["cache-control"] for page in pages} == {"no-cache"})


def test_qr_code_is_an_image(app: FastAPI):
    answer = make_client(app, "127.0.0.1").get("/api/admin/qr.svg")

    assume(answer.headers["content-type"] == "image/svg+xml")
    assume(answer.text.startswith("<svg xmlns="))
