// The queue and the search, for the guests' page and the host's page

const REFRESH_MS = 3000;
const TYPING_PAUSE_MS = 450; // Every search costs Spotify requests, so only once the typing pauses
const MIN_QUERY_LENGTH = 2;
const MESSAGE_MS = 4000;
const SVG_NAMESPACE = "http://www.w3.org/2000/svg";
const OWN_ENTRIES_KEY = "jukebox-own-entries";
const NAME_COLORS = ["#8FC9AE", "#F5C3A0", "#B9CBEF", "#F2D27A", "#D6BCE8", "#F5A3B5"];

export function pickNameColor(name) {
  let hash = 0;
  for (const character of name.toLowerCase()) hash = (hash * 31 + character.codePointAt(0)) >>> 0;
  return NAME_COLORS[hash % NAME_COLORS.length];
}

export function create(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

export function createPill(name) {
  const pill = create("span", "pill", name);
  pill.style.background = pickNameColor(name);
  return pill;
}

export function getPlaylistText(view) {
  return view.playlist_name ? `playlist “${view.playlist_name}”` : "the playlist";
}

function createSong(tag, song, extra) {
  const row = create(tag, "song");
  const cover = create(song.image_url ? "img" : "div", "cover");
  if (song.image_url) {
    cover.src = song.image_url;
    cover.alt = "";
    cover.loading = "lazy";
  }
  const words = create("div", "words");
  words.append(create("div", "title", song.name), create("div", "artist", song.artists.join(", ")));
  row.append(cover, words);
  if (extra) row.append(extra);
  return row;
}

// Two arrows, up and down: tells that a song in the queue can move
function createMoveIcon() {
  const icon = document.createElementNS(SVG_NAMESPACE, "svg");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.setAttribute("class", "move-icon");
  icon.setAttribute("aria-hidden", "true");
  const arrows = document.createElementNS(SVG_NAMESPACE, "path");
  arrows.setAttribute("d", "M8 20V4M3.5 8.5 8 4l4.5 4.5M16 4v16M11.5 15.5 16 20l4.5-4.5");
  icon.append(arrows);
  return icon;
}

export class ApiError extends Error {
  constructor(status, answer) {
    super(typeof answer?.detail === "string" ? answer.detail : "Something went wrong, try again");
    this.status = status;
    this.reason = answer?.reason;
  }
}

export async function callApi(method, path, { body, headers = {} } = {}) {
  let response;
  try {
    response = await fetch(path, {
      method,
      headers: body ? { ...headers, "Content-Type": "application/json" } : headers,
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, { detail: "No connection to the jukebox" });
  }
  const text = await response.text();
  let answer = null;
  try {
    answer = text ? JSON.parse(text) : null;
  } catch {
    // An error page of a server in between
  }
  if (!response.ok) throw new ApiError(response.status, answer);
  return answer;
}

export class PartyPage {
  // getGuest gives the name that songs are added with, onGone is called when the party's address changed
  constructor({ basePath = "", headers = {}, getGuest, onGone = () => {} }) {
    this.basePath = basePath;
    this.headers = headers;
    this.getGuest = getGuest;
    this.onGone = onGone;
    this.openEntryId = null;
    this.query = "";
    this.view = null;
    this.viewKey = "";

    this.now = document.querySelector("#now");
    this.queue = document.querySelector("#queue");
    this.queueSection = document.querySelector("#queue-section");
    this.results = document.querySelector("#results");
    this.search = document.querySelector("#search");
    this.message = document.querySelector("#message");
    // Only this phone knows which songs it added: two guests may have the same name
    this.ownEntryIds = new Set(JSON.parse(localStorage.getItem(OWN_ENTRIES_KEY) ?? "[]"));
    this.removeOwnButton = document.querySelector("#remove-own"); // Not on the host's page
    this.removeOwnButton?.addEventListener("click", () => this.confirmRemoveOwn());

    this.search.addEventListener("input", () => {
      clearTimeout(this.typingTimer);
      this.typingTimer = setTimeout(() => this.find(), TYPING_PAUSE_MS);
    });
    document.addEventListener("visibilitychange", () => this.refresh());
  }

  start() {
    this.refresh();
    setInterval(() => this.refresh(), REFRESH_MS);
  }

  call(method, path, body) {
    return callApi(method, `${this.basePath}/api/party/${path}`, { body, headers: this.headers });
  }

  async refresh() {
    if (document.hidden) return;
    try {
      this.view = await this.call("GET", "state");
      this.render();
      if (this.isOffline) this.hideMessage();
      this.isOffline = false;
    } catch (error) {
      if (error.status === 404) return this.onGone();
      if (error.status === 429) return;
      this.isOffline = true;
      this.show("Lost the jukebox for a moment, trying again", { stays: true });
    }
  }

  // Runs one of the guest's actions, and shows what went wrong if it did
  async run(action) {
    try {
      await action();
    } catch (error) {
      this.show(error.status === 404 ? "That song just left the queue" : error.message);
    }
    this.refresh();
  }

  async find() {
    const query = this.search.value.trim();
    this.query = query;
    const isSearching = query.length >= MIN_QUERY_LENGTH;
    this.queueSection.hidden = isSearching;
    this.results.hidden = !isSearching;
    if (!isSearching) return;
    try {
      const songs = await this.call("GET", `search?q=${encodeURIComponent(query)}`);
      if (query !== this.query) return; // The guest typed on in the meantime
      this.results.replaceChildren(
        ...songs.map((song) => {
          const row = createSong("button", song, create("span", "plus", "+"));
          row.setAttribute("aria-label", `Add ${song.name} by ${song.artists.join(", ")}`);
          row.addEventListener("click", () => this.add(song, row));
          return row;
        }),
      );
      if (!songs.length) this.results.append(create("p", "empty", `Nothing found for “${query}”`));
    } catch (error) {
      if (query !== this.query) return;
      const text = error.status === 503 ? "Lots of people are searching. Trying again in a moment…" : error.message;
      this.results.replaceChildren(create("p", "empty", text));
      if (error.status === 503) this.typingTimer = setTimeout(() => this.find(), 5000);
    }
  }

  async add(song, row, isConfirmed = false) {
    row.disabled = true;
    try {
      const entry = await this.call("POST", "queue", { song, guest: this.getGuest(), is_confirmed: isConfirmed });
      this.ownEntryIds.add(entry.id);
      localStorage.setItem(OWN_ENTRIES_KEY, JSON.stringify([...this.ownEntryIds]));
      this.search.value = "";
      this.find();
      this.show(`Added ${song.name}`);
      this.refresh();
    } catch (error) {
      if (!error.reason) return this.show(error.message);
      const warning = error.reason === "in_queue" ? "is already in the queue" : "played less than two hours ago";
      this.show(`${song.name} ${warning}`, {
        stays: true,
        buttons: [
          ["Add it anyway", "primary", () => this.add(song, row, true)],
          ["Never mind", "secondary", () => this.hideMessage()],
        ],
      });
    } finally {
      row.disabled = false;
    }
  }

  getOwnEntries() {
    return this.view.queue.filter((entry) => this.ownEntryIds.has(entry.id));
  }

  confirmRemoveOwn() {
    const nSongs = this.getOwnEntries().length;
    this.show(nSongs === 1 ? "Remove your song from the queue?" : `Remove your ${nSongs} songs from the queue?`, {
      stays: true,
      buttons: [
        ["Remove", "primary", () => this.removeOwn()],
        ["Keep", "secondary", () => this.hideMessage()],
      ],
    });
  }

  async removeOwn() {
    this.hideMessage();
    await this.run(async () => {
      for (const entry of this.getOwnEntries()) {
        await this.call("DELETE", `queue/${entry.id}`).catch((error) => {
          if (error.status !== 404) throw error; // Someone else was first, or it just started
        });
      }
      this.show("Your songs are out of the queue");
    });
  }

  show(text, { stays = false, buttons = [] } = {}) {
    clearTimeout(this.messageTimer);
    this.message.replaceChildren(create("div", "", text));
    if (buttons.length) {
      const row = create("div", "buttons");
      for (const [label, className, onClick] of buttons) {
        const button = create("button", className, label);
        button.addEventListener("click", onClick);
        row.append(button);
      }
      this.message.append(row);
    }
    this.message.hidden = false;
    if (!stays) this.messageTimer = setTimeout(() => this.hideMessage(), MESSAGE_MS);
  }

  hideMessage() {
    this.message.hidden = true;
  }

  render() {
    const { now_playing: now, next_up: nextUp, queue, playlist_name: playlistName } = this.view;
    // Only when something changed, so nothing moves under a finger
    const entryIds = queue.map((entry) => entry.id);
    const key = JSON.stringify([now?.song.uri, now?.guest, nextUp?.id, entryIds, this.openEntryId, playlistName]);
    if (key === this.viewKey) return;
    this.viewKey = key;

    if (now) {
      const row = createSong("div", now.song, now.guest && createPill(now.guest));
      if (!now.guest) row.querySelector(".words").append(create("div", "artist", `From ${getPlaylistText(this.view)}`));
      this.now.replaceChildren(row);
    } else {
      this.now.replaceChildren(create("div", "title", "The music hasn't started yet"));
    }

    const rows = [];
    if (nextUp) {
      const row = createSong("div", nextUp.song, createPill(nextUp.guest));
      row.querySelector(".artist").textContent = "Plays right after this one";
      rows.push(row);
    }
    if (queue.length) rows.push(create("p", "hint", "Tap a song to move or remove it"));
    queue.forEach((entry, position) => rows.push(...this.createEntry(entry, position, queue.length)));
    const nSongs = queue.length + (nextUp ? 1 : 0);
    if (!nSongs) rows.push(create("p", "empty", "The queue is empty, so your song plays next!"));
    if (playlistName) {
      const when = !nSongs ? "Until then" : nSongs === 1 ? "After this" : "After these";
      rows.push(create("p", "quiet", `${when}: ${getPlaylistText(this.view)}`));
    }
    this.queue.replaceChildren(...rows);
    if (this.removeOwnButton) this.removeOwnButton.hidden = !this.getOwnEntries().length;
  }

  createEntry(entry, position, length) {
    const row = createSong("button", entry.song, createPill(entry.guest));
    row.append(createMoveIcon());
    const isOpen = entry.id === this.openEntryId;
    row.setAttribute("aria-expanded", String(isOpen));
    row.addEventListener("click", () => {
      this.openEntryId = isOpen ? null : entry.id;
      this.render();
    });
    if (!isOpen) return [row];

    const actions = create("div", "actions");
    const addAction = (label, isEnabled, action) => {
      const button = create("button", "secondary", label);
      button.disabled = !isEnabled;
      button.addEventListener("click", () => this.run(action));
      actions.append(button);
    };
    const move = (to) => () => this.call("POST", `queue/${entry.id}/move`, { position: to });
    addAction("Move up", position > 0, move(position - 1));
    addAction("Move down", position < length - 1, move(position + 1));
    addAction("Play next", position > 0, move(0));
    addAction("Remove", true, () => this.call("DELETE", `queue/${entry.id}`));
    return [row, actions];
  }
}
