from unittest.mock import MagicMock

import pytest
from pytest_assume.plugin import assume
from selecta import MusicProvider, RateLimitedError

from jukebox.exceptions import SearchPausedError
from jukebox.song_search import MAX_SEARCHES_PER_WINDOW, SongSearch
from tests.fake_spotify import FakeSpotify, make_track


@pytest.fixture
def provider() -> MagicMock:
    return MagicMock(spec=MusicProvider, search_tracks=MagicMock(return_value=[make_track(1)]))


def test_same_search_goes_to_spotify_once(provider: MagicMock, spotify: FakeSpotify):
    search = SongSearch(provider, spotify.clock)

    results = [search.search(query) for query in ("Robyn", " robyn ", "ROBYN")]

    assume(provider.search_tracks.call_count == 1)
    assume(all(songs[0].name == "Song 1" for songs in results))


def test_searching_pauses_before_spotify_is_too_busy(provider: MagicMock, spotify: FakeSpotify):
    search = SongSearch(provider, spotify.clock)
    for number in range(MAX_SEARCHES_PER_WINDOW):
        search.search(f"song {number}")

    with pytest.raises(SearchPausedError):
        search.search("one more")
    spotify.sleep(30)

    assert search.search("one more")


def test_search_waits_as_long_as_spotify_asks(provider: MagicMock, spotify: FakeSpotify):
    search = SongSearch(provider, spotify.clock)
    provider.search_tracks.side_effect = RateLimitedError("Slow down", retry_after=60)
    with pytest.raises(SearchPausedError):
        search.search("robyn")
    spotify.sleep(59)

    with pytest.raises(SearchPausedError):
        search.search("robyn")

    assert provider.search_tracks.call_count == 1
