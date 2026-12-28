import pytest
from pytest_assume.plugin import assume
from selecta import ProviderError, RateLimitedError

from jukebox.conductor import Conductor
from jukebox.exceptions import NoPlaylistError
from jukebox.party import Party
from tests.conftest import PLAYLIST, let_time_pass, make_conductor, make_song
from tests.fake_spotify import FakeSpotify, make_track

SONG: int = 180


def add_songs(party: Party, *numbers: int) -> None:
    for number in numbers:
        party.add(make_song(number), "Noor", is_confirmed=True)


def test_ten_guest_songs_play_by_themselves_in_order(spotify: FakeSpotify, party: Party, started: Conductor):
    add_songs(party, *range(1, 11))

    let_time_pass(spotify, started, 12 * SONG)

    assume(spotify.history[1:11] == list(range(1, 11)))
    assume(spotify.history[11] >= 1000)  # The playlist goes on when the queue is empty
    assume(party.get_state().queue == [])


def test_queue_stays_changeable_until_the_end_of_the_song(spotify: FakeSpotify, party: Party, started: Conductor):
    add_songs(party, 1, 2)
    let_time_pass(spotify, started, SONG - 30)
    party.move(party.get_state().queue[1].id, 0)

    let_time_pass(spotify, started, 40)

    assert spotify.history[1] == 2


def test_same_song_twice_in_a_row_plays_twice(spotify: FakeSpotify, party: Party, started: Conductor):
    add_songs(party, 1, 1, 2)

    let_time_pass(spotify, started, 4 * SONG)

    assert spotify.history[1:4] == [1, 1, 2]


def test_skip_goes_to_the_first_guest_song(spotify: FakeSpotify, party: Party, started: Conductor):
    let_time_pass(spotify, started, 10)
    add_songs(party, 1, 2)

    started.skip()
    let_time_pass(spotify, started, 10)

    state = party.get_state()
    assume(spotify.history[-1] == 1)
    assume(state.current is not None and state.current.guest == "Noor")
    assume([entry.song.name for entry in state.queue] == ["Song 2"])


def test_skip_after_hand_over_does_not_lose_a_song(spotify: FakeSpotify, party: Party, started: Conductor):
    add_songs(party, 1, 2)
    let_time_pass(spotify, started, SONG - 10)

    started.skip()
    let_time_pass(spotify, started, SONG + 10)

    assert spotify.history[1:3] == [1, 2]


def test_restart_during_a_guest_song_goes_on(spotify: FakeSpotify, party: Party, started: Conductor):
    add_songs(party, 1, 2)
    let_time_pass(spotify, started, SONG + 30)

    restarted = make_conductor(spotify, party)
    let_time_pass(spotify, restarted, 10)
    current = party.get_state().current
    let_time_pass(spotify, restarted, SONG)

    assume(current is not None and current.song.name == "Song 1")
    assume(spotify.history[1:3] == [1, 2])


def test_restart_after_hand_over_does_not_queue_twice(spotify: FakeSpotify, party: Party, started: Conductor):
    add_songs(party, 1)
    let_time_pass(spotify, started, SONG - 10)

    let_time_pass(spotify, make_conductor(spotify, party), 2 * SONG)

    assert spotify.history.count(1) == 1


def test_refused_song_is_tried_again(spotify: FakeSpotify, party: Party, started: Conductor):
    add_songs(party, 1)
    spotify.queue_error = RateLimitedError("Slow down", retry_after=6)
    let_time_pass(spotify, started, SONG - 10)
    assume(started.problem is not None)
    spotify.queue_error = None

    let_time_pass(spotify, started, 20)

    assume(spotify.history[1] == 1)
    assume(started.problem is None)


def test_lost_answer_does_not_queue_twice(spotify: FakeSpotify, party: Party, started: Conductor):
    add_songs(party, 1)
    spotify.queue_error = ProviderError("Could not reach Spotify")
    spotify.is_queue_error_after_success = True

    let_time_pass(spotify, started, 3 * SONG)

    assert spotify.history.count(1) == 1


def test_song_that_spotify_drops_comes_back(spotify: FakeSpotify, party: Party, started: Conductor):
    add_songs(party, 1)
    let_time_pass(spotify, started, SONG - 10)
    spotify.queue.clear()

    let_time_pass(spotify, started, 4 * SONG)

    assert spotify.history.count(1) == 1


def test_song_already_in_spotifys_queue_plays_first(spotify: FakeSpotify, party: Party, started: Conductor):
    spotify.queue.append(make_track(99))
    add_songs(party, 1)

    let_time_pass(spotify, started, 3 * SONG)

    assert spotify.history[1:3] == [99, 1]


def test_new_playlist_waits_for_the_guest_song(spotify: FakeSpotify, party: Party, started: Conductor):
    add_songs(party, 1)
    let_time_pass(spotify, started, SONG + 10)
    started.set_playlist(PLAYLIST.model_copy(update={"name": "Other"}))

    let_time_pass(spotify, started, 100)
    is_pending_during_song = party.get_state().is_playlist_switch_pending
    let_time_pass(spotify, started, 100)

    assume(is_pending_during_song)
    assume(not party.get_state().is_playlist_switch_pending)


def test_pause_holds_the_queue(spotify: FakeSpotify, party: Party, started: Conductor):
    add_songs(party, 1)
    started.pause()
    let_time_pass(spotify, started, 3 * SONG)
    assume(1 not in spotify.history)

    started.resume()
    let_time_pass(spotify, started, SONG)

    assume(spotify.history[1] == 1)


def test_tv_page_that_restarted_gets_the_music_back(spotify: FakeSpotify, party: Party, started: Conductor):
    for _ in range(12):
        started.on_speaker_report("new device", None, is_playing=False, progress_ms=0, is_active=False)
        let_time_pass(spotify, started, 1)

    assume(party.get_state().is_on)
    assume(spotify.n_transfers == 1)


def test_start_without_playlist_explains_itself(conductor: Conductor):
    with pytest.raises(NoPlaylistError):
        conductor.start()
