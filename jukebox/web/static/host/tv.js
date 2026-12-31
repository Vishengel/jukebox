import { callApi, create, createPill, getPlaylistText } from "/assets/guest/party.js";

const REFRESH_MS = 1000;
const ADDED_MS = 6000;
const MAX_ROWS = 12;
const ROW_HEIGHT = 76;
const MAX_TITLE_SIZE = 88;
const MIN_TITLE_SIZE = 40;
const MAX_TITLE_HEIGHT = 172;
const MAX_WHO_SIZE = 36;
const MIN_WHO_SIZE = 28;
const FALLBACK_COLOR = "#17474c";

const stage = document.querySelector("#stage");
const cover = document.querySelector("#cover");
const title = document.querySelector("#title");
const added = document.querySelector("#added");
const more = document.querySelector("#more");
const list = document.querySelector("#list");
const rows = new Map(); // By entry id, so a row slides to its new place

let startedAt = null;
let songUri = null;
let knownEntryIds = null;
let nowPlaying = null;
let receivedAt = 0;
let addedTimer = null;

function fitStage() {
  const scale = Math.min(innerWidth / 1920, innerHeight / 1080);
  stage.style.transform = `scale(${scale}) translate(-50%, -50%)`;
}

function formatTime(milliseconds) {
  const seconds = Math.floor(milliseconds / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

// The cover's most present color, made dark enough for the light text on it
function pickPanelColor(image) {
  const size = 32;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  context.drawImage(image, 0, 0, size, size);
  const { data } = context.getImageData(0, 0, size, size);
  const hues = Array.from({ length: 12 }, () => ({ weight: 0, saturation: 0, x: 0, y: 0 }));
  for (let index = 0; index < data.length; index += 4) {
    const [red, green, blue] = [data[index] / 255, data[index + 1] / 255, data[index + 2] / 255];
    const max = Math.max(red, green, blue);
    const range = max - Math.min(red, green, blue);
    if (range < 0.12) continue; // Grey says nothing about the hue
    let hue = max === red ? (green - blue) / range : max === green ? 2 + (blue - red) / range : 4 + (red - green) / range;
    hue = ((hue * 60) + 360) % 360;
    const bucket = hues[Math.floor(hue / 30) % 12];
    bucket.weight += range;
    bucket.saturation += range * (range / max);
    bucket.x += range * Math.cos((hue * Math.PI) / 180);
    bucket.y += range * Math.sin((hue * Math.PI) / 180);
  }
  const best = hues.reduce((a, b) => (b.weight > a.weight ? b : a));
  if (best.weight < 8) return "hsl(165 12% 20%)"; // A black and white cover
  const hue = ((Math.atan2(best.y, best.x) * 180) / Math.PI + 360) % 360;
  const saturation = Math.min(55, Math.max(30, (best.saturation / best.weight) * 60));
  return `hsl(${Math.round(hue)} ${Math.round(saturation)}% 21%)`;
}

function setPanelColor(color) {
  document.querySelector("#panel").style.backgroundColor = color;
}
cover.addEventListener("load", () => {
  try {
    setPanelColor(pickPanelColor(cover));
  } catch {
    setPanelColor(FALLBACK_COLOR); // The browser may refuse to read the picture's colors
  }
});
cover.addEventListener("error", () => {
  cover.hidden = true;
  setPanelColor(FALLBACK_COLOR);
});

function fitTitle() {
  let size = MAX_TITLE_SIZE;
  do {
    title.style.fontSize = `${size}px`;
    size -= 4;
  } while (title.offsetHeight > MAX_TITLE_HEIGHT && size >= MIN_TITLE_SIZE);
}


function fitWho(who) {
  const text = who.querySelector(".playlist");
  who.style.fontSize = "";
  for (let size = MAX_WHO_SIZE; text && text.scrollWidth > text.clientWidth && size >= MIN_WHO_SIZE; size -= 2) {
    who.style.fontSize = `${size}px`;
  }
}

function renderNowPlaying(view) {
  nowPlaying = view.now_playing;
  receivedAt = performance.now();
  document.querySelector("#progress").hidden = document.querySelector("#who").hidden = !nowPlaying;
  const who = document.querySelector("#who");
  if (!nowPlaying) {
    songUri = null;
    cover.hidden = true;
    title.textContent = "Almost party time";
    document.querySelector("#artist").textContent = "Your songs can go in already";
    fitTitle();
    return;
  }
  const { song, guest } = nowPlaying;
  if (guest) who.replaceChildren(createPill(guest), create("span", "", "picked this"));
  else who.replaceChildren(create("span", "playlist", view.playlist_name ? `From ${getPlaylistText(view)}` : ""));
  fitWho(who);
  if (song.uri === songUri) return;
  songUri = song.uri;
  title.textContent = song.name;
  document.querySelector("#artist").textContent = song.artists.join(", ");
  document.querySelector("#duration").textContent = song.duration_ms ? formatTime(song.duration_ms) : "";
  cover.hidden = !song.image_url;
  if (song.image_url) cover.src = song.image_url;
  else setPanelColor(FALLBACK_COLOR);
  fitTitle();
}

function renderProgress() {
  if (!nowPlaying) return;
  const duration = nowPlaying.song.duration_ms ?? 0;
  const sinceReceived = nowPlaying.is_playing ? performance.now() - receivedAt : 0;
  const progress = Math.min(duration, nowPlaying.progress_ms + sinceReceived);
  document.querySelector("#elapsed").textContent = formatTime(progress);
  document.querySelector("#bar").style.transform = `scaleX(${duration ? progress / duration : 0})`;
}

function createRow(song, guest) {
  const row = create("div", "row new");
  const picture = create(song.image_url ? "img" : "div", "cover");
  if (song.image_url) picture.src = song.image_url;
  const words = create("div", "words");
  words.append(create("div", "title", song.name), create("div", "artist", song.artists.join(", ")));
  row.append(create("div", "number"), picture, words);
  if (guest) row.append(createPill(guest));
  return row;
}

function renderList(view) {
  const entries = [view.next_up, ...view.queue].filter(Boolean);
  const isGuestList = entries.length > 0;
  const lines = isGuestList
    ? entries.map(({ id, song, guest }) => ({ id, song, guest }))
    : view.upcoming_songs.map((song, index) => ({ id: `${song.uri} ${index}`, song }));
  const shown = lines.slice(0, MAX_ROWS);

  document.querySelector("#list-title").textContent = isGuestList
    ? "Up next"
    : view.playlist_name ? `Queue is empty. Next up: ${getPlaylistText(view)}` : "Nothing up next yet";
  const isCalling = !isGuestList && !view.playlist_name && Boolean(view.default_song);
  document.querySelector("#call").hidden = !isCalling;
  document.querySelector("#list-title").hidden = isCalling;
  const switching = document.querySelector("#switching");
  switching.textContent = "Starts after this song";
  switching.hidden = isGuestList || isCalling || !view.is_playlist_switch_pending;
  document.querySelector("#invite-title").textContent = isGuestList ? "Add your song" : "Join the jukebox";
  document.querySelector("#invite-how").textContent = isGuestList ? "Scan with your phone" : "Scan, and your song plays next";
  const afterList = document.querySelector("#after-list");
  afterList.textContent = `After ${lines.length === 1 ? "this" : "these"}: ${getPlaylistText(view)}`;
  afterList.style.transform = `translateY(${lines.length * ROW_HEIGHT}px)`;
  afterList.hidden = !isGuestList || !view.playlist_name || lines.length >= MAX_ROWS;
  const nMore = isGuestList ? lines.length - shown.length : 0;
  more.textContent = nMore ? `${nMore} more after these` : "";

  const shownIds = new Set(shown.map((line) => line.id));
  for (const [id, row] of rows) {
    if (shownIds.has(id)) continue;
    rows.delete(id);
    row.style.opacity = 0;
    setTimeout(() => row.remove(), 400);
  }
  shown.forEach((line, position) => {
    let row = rows.get(line.id);
    const isNew = !row;
    if (isNew) {
      row = createRow(line.song, line.guest);
      rows.set(line.id, row);
      list.append(row);
    }
    row.querySelector(".number").textContent = position + 1;
    row.style.transform = `translateY(${position * ROW_HEIGHT}px)`;
    if (isNew) requestAnimationFrame(() => requestAnimationFrame(() => row.classList.remove("new")));
  });
  announceAdded(entries);
}

function announceAdded(entries) {
  const newEntry = knownEntryIds && entries.findLast((entry) => !knownEntryIds.has(entry.id));
  knownEntryIds = new Set([...(knownEntryIds ?? []), ...entries.map((entry) => entry.id)]);
  if (!newEntry) return;
  added.replaceChildren(createPill(newEntry.guest), create("span", "words", `added ${newEntry.song.name}`));
  added.hidden = false;
  more.hidden = true;
  clearTimeout(addedTimer);
  addedTimer = setTimeout(() => {
    added.hidden = true;
    more.hidden = false;
  }, ADDED_MS);
}

async function refresh() {
  try {
    const view = await callApi("GET", "/api/admin/state");
    startedAt ??= view.started_at;
    // After an update of the app, but not during the party: this page is also the speaker
    if (view.started_at !== startedAt) {
      if (!view.is_on) return location.reload();
      startedAt = view.started_at;
      document.querySelector("#qr img").src = `/api/admin/qr.svg?${startedAt}`; // The guests' address may be new
    }
    renderNowPlaying(view);
    renderList(view);
  } catch (error) {
    console.warn("The jukebox doesn't answer, trying again:", error.message);
  }
  setTimeout(refresh, REFRESH_MS);
}

addEventListener("resize", fitStage);
fitStage();
await document.fonts.load('750 88px "Bricolage Grotesque"');
setInterval(renderProgress, 250);
refresh();
