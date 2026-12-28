from pathlib import Path
from typing import cast

import pytest
from selecta.spotify import SpotifyPlayer

from jukebox.conductor import Conductor
from jukebox.models import BasePlaylist, Song
from jukebox.party import Party
from tests.fake_spotify import FakeSpotify, make_track

PLAYLIST = BasePlaylist(uri="spotify:playlist:abc", name="NYE", n_tracks=None)


def make_song(number: int) -> Song:
    return Song.from_track(make_track(number))


@pytest.fixture
def spotify() -> FakeSpotify:
    return FakeSpotify()


@pytest.fixture
def party(tmp_path: Path) -> Party:
    return Party(tmp_path / "party.json")


@pytest.fixture
def conductor(spotify: FakeSpotify, party: Party) -> Conductor:
    return make_conductor(spotify, party)


def make_conductor(spotify: FakeSpotify, party: Party) -> Conductor:
    return Conductor(
        cast(SpotifyPlayer, spotify),
        party,
        own_speaker_name="Woonkamer",
        clock=spotify.clock,
        sleep=spotify.sleep,
    )


def let_time_pass(spotify: FakeSpotify, conductor: Conductor, seconds: int) -> None:
    for _ in range(seconds):
        spotify.sleep(1)
        conductor.tick()


@pytest.fixture
def started(conductor: Conductor) -> Conductor:
    """Conductor with the host's playlist playing."""
    conductor.set_playlist(PLAYLIST)
    conductor.start()
    return conductor
