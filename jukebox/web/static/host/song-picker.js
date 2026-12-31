// Searches one song for the host: the default song
import { create, createSong, MIN_QUERY_LENGTH, TYPING_PAUSE_MS } from "/assets/guest/party.js";

export class SongPicker {
  constructor({ search, onPick, onClear }) {
    this.searchSongs = search;
    this.onPick = onPick;
    this.onClear = onClear;
    this.current = null;
    this.dialog = document.querySelector("#song-picker");
    this.input = document.querySelector("#song-picker-search");
    this.list = document.querySelector("#song-picker-list");
    this.input.addEventListener("input", () => {
      clearTimeout(this.typingTimer);
      this.typingTimer = setTimeout(() => this.find(), TYPING_PAUSE_MS);
    });
    document.querySelector("#song-picker-close").addEventListener("click", () => this.dialog.close());
  }

  open(current) {
    this.current = current;
    this.input.value = "";
    this.dialog.showModal();
    this.find();
  }

  createRow(song, onClick, extra) {
    const row = createSong("button", song, extra);
    row.addEventListener("click", () => {
      this.dialog.close();
      onClick();
    });
    return row;
  }

  async find() {
    const query = this.input.value.trim();
    if (query.length < MIN_QUERY_LENGTH) {
      const rows = this.current ? [this.createRow(this.current, () => this.onClear(), create("span", "", "Remove"))] : [];
      this.list.replaceChildren(...rows);
      return;
    }
    let rows;
    try {
      const songs = await this.searchSongs(query);
      rows = songs.map((song) => this.createRow(song, () => this.onPick(song)));
      if (!rows.length) rows = [create("p", "empty", `Nothing found for “${query}”`)];
    } catch (error) {
      rows = [create("p", "empty", error.message)];
    }
    if (query === this.input.value.trim()) this.list.replaceChildren(...rows); // Else the host typed on
  }
}
