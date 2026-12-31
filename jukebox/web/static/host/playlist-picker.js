// The list of the host's playlists. Spotify tells nothing about their folders, so this has a search and two groups
import { create } from "/assets/guest/party.js";

const SORT_KEY = "jukebox-playlist-sort";
const ALPHABETICAL = "alphabetical";
const SPOTIFY_ORDER = "spotify";
const GROUP_TITLES = { own: "Yours", followed: "Followed" };

// So "ubermeuk" finds "Übermeuk"
function simplify(text) {
  return text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
}

function getGroup(playlist) {
  return playlist.is_own === false ? "followed" : "own";
}

export class PlaylistPicker {
  constructor({ onPick, onClear }) {
    this.onPick = onPick;
    this.onClear = onClear;
    this.canClear = false;
    this.playlists = [];
    this.currentUri = null;
    this.group = "own";
    this.sort = localStorage.getItem(SORT_KEY) ?? ALPHABETICAL;

    this.dialog = document.querySelector("#picker");
    this.search = document.querySelector("#picker-search");
    this.list = document.querySelector("#picker-list");
    this.sortButton = document.querySelector("#picker-sort");
    this.groupButtons = [...this.dialog.querySelectorAll("[data-group]")];

    this.search.addEventListener("input", () => this.render());
    document.querySelector("#picker-close").addEventListener("click", () => this.dialog.close());
    for (const button of this.groupButtons) {
      button.addEventListener("click", () => {
        this.group = button.dataset.group;
        this.search.value = "";
        this.render();
      });
    }
    this.sortButton.addEventListener("click", () => {
      this.sort = this.sort === ALPHABETICAL ? SPOTIFY_ORDER : ALPHABETICAL;
      localStorage.setItem(SORT_KEY, this.sort);
      this.render();
    });
  }

  // canClear: whether something else can play without a playlist
  open(playlists, currentUri, canClear) {
    this.canClear = canClear && Boolean(currentUri);
    this.playlists = playlists;
    this.currentUri = currentUri;
    const current = playlists.find((playlist) => playlist.uri === currentUri);
    this.group = current ? getGroup(current) : "own";
    this.search.value = "";
    this.dialog.showModal();
    // Otherwise the search gets the focus, and the phone's keyboard covers half of the list
    document.activeElement.blur();
    this.render();
  }

  render() {
    const words = simplify(this.search.value).split(/\s+/).filter(Boolean);
    const isSearching = words.length > 0;
    const matches = this.playlists.filter((playlist) => {
      const text = simplify(`${playlist.name} ${playlist.is_own === false ? playlist.owner_name ?? "" : ""}`);
      return words.every((word) => text.includes(word));
    });
    if (this.sort === ALPHABETICAL) {
      matches.sort((a, b) => a.name.localeCompare(b.name, "nl", { numeric: true, ignorePunctuation: true }));
    }

    this.sortButton.textContent = this.sort === ALPHABETICAL ? "A to Z" : "Spotify order";
    for (const button of this.groupButtons) {
      const { group } = button.dataset;
      button.textContent = `${GROUP_TITLES[group]} ${matches.filter((playlist) => getGroup(playlist) === group).length}`;
      button.setAttribute("aria-pressed", String(!isSearching && group === this.group));
    }

    const rows = [];
    if (this.canClear && !isSearching) rows.push(this.createClearRow());
    for (const group of isSearching ? Object.keys(GROUP_TITLES) : [this.group]) {
      const inGroup = matches.filter((playlist) => getGroup(playlist) === group);
      if (isSearching && inGroup.length) rows.push(create("h2", "", GROUP_TITLES[group]));
      rows.push(...inGroup.map((playlist) => this.createRow(playlist)));
    }
    if (!rows.length) rows.push(create("p", "empty", isSearching ? "No playlist with that name" : "No playlists here"));
    this.list.replaceChildren(...rows);
    this.dialog.scrollTop = 0;
  }

  createClearRow() {
    const row = create("button", "song");
    const words = create("div", "words");
    words.append(create("div", "title", "No playlist"), create("div", "artist", "Only your default song, over and over"));
    row.append(words);
    row.addEventListener("click", () => {
      this.dialog.close();
      this.onClear();
    });
    return row;
  }

  createRow(playlist) {
    const isCurrent = playlist.uri === this.currentUri;
    const row = create("button", isCurrent ? "song current" : "song");
    if (isCurrent) row.setAttribute("aria-current", "true");
    const details = [
      isCurrent && "Your playlist now",
      playlist.n_tracks && `${playlist.n_tracks} ${playlist.n_tracks === 1 ? "song" : "songs"}`,
      playlist.is_own === false && playlist.owner_name && `by ${playlist.owner_name}`,
    ];
    const words = create("div", "words");
    words.append(create("div", "title", playlist.name), create("div", "artist", details.filter(Boolean).join(", ")));
    row.append(words);
    row.addEventListener("click", () => {
      this.dialog.close();
      if (!isCurrent) this.onPick(playlist);
    });
    return row;
  }
}
