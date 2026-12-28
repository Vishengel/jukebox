from pathlib import Path

import pytest
from pytest_assume.plugin import assume

from jukebox.exceptions import DuplicateReason, DuplicateSongError, UnknownEntryError
from jukebox.party import Party
from tests.conftest import make_song


def test_duplicate_only_goes_in_after_confirming(party: Party):
    party.add(make_song(1), "Noor", is_confirmed=False)

    with pytest.raises(DuplicateSongError) as error:
        party.add(make_song(1), "Bram", is_confirmed=False)
    party.add(make_song(1), "Bram", is_confirmed=True)

    assume(error.value.reason == DuplicateReason.IN_QUEUE)
    assume([entry.guest for entry in party.get_state().queue] == ["Noor", "Bram"])


def test_song_that_just_played_gives_a_warning(party: Party):
    party.on_song_started(make_song(1))
    party.on_song_started(make_song(2))

    with pytest.raises(DuplicateSongError) as error:
        party.add(make_song(1), "Noor", is_confirmed=False)

    assert error.value.reason == DuplicateReason.PLAYED_RECENTLY


def test_move_and_remove(party: Party):
    entries = [party.add(make_song(number), "Noor", is_confirmed=False) for number in (1, 2, 3)]

    party.move(entries[2].id, 0)
    party.remove(entries[0].id)

    assert [entry.song.name for entry in party.get_state().queue] == ["Song 3", "Song 2"]


def test_song_given_to_spotify_can_not_be_removed(party: Party):
    entry = party.add(make_song(1), "Noor", is_confirmed=False)
    party.take_next()

    with pytest.raises(UnknownEntryError):
        party.remove(entry.id)


def test_queue_survives_a_restart(tmp_path: Path):
    Party(tmp_path / "party.json").add(make_song(1), "Noor", is_confirmed=False)

    assert [entry.guest for entry in Party(tmp_path / "party.json").get_state().queue] == ["Noor"]
