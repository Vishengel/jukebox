import { callApi, create, PartyPage } from "/assets/guest/party.js";
import { PlaylistPicker } from "/assets/host/playlist-picker.js";

const REFRESH_MS = 3000;
const playButton = document.querySelector("#play");
const playlistButton = document.querySelector("#playlist");
const speakerSelect = document.querySelector("#speaker");
const problem = document.querySelector("#problem");

let state = null;
let playlists = [];
let areSpeakersLoaded = false;

const page = new PartyPage({ getGuest: () => state?.host_name ?? "Host" });
const picker = new PlaylistPicker((playlist) => act("PUT", "playlist", playlist));

function addOption(select, value, label) {
  const option = create("option", "", label);
  option.value = value;
  select.append(option);
}

async function refresh() {
  if (document.hidden) return;
  try {
    state = await callApi("GET", "/api/admin/state");
  } catch {
    return; // The page itself already tells that the jukebox is gone
  }
  playButton.textContent = !state.is_on ? "Start the music" : state.is_paused ? "Play" : "Pause";
  playButton.disabled = !state.playlist;
  document.querySelector("#playlist-name").textContent = state.playlist?.name ?? "Pick a playlist";
  document.querySelector("#skip").disabled = !state.is_on;
  document.querySelector("#switching").hidden = !state.is_playlist_switch_pending;
  const afterQueue = document.querySelector("#after-queue");
  afterQueue.textContent = `Then your playlist ${state.playlist?.name}`;
  afterQueue.hidden = !state.playlist;
  const text = !state.is_logged_in ? "Not logged in to Spotify. Log in as described in SETUP.md." : state.problem;
  problem.textContent = text ?? "";
  problem.hidden = !text;
  if (state.is_logged_in && !areSpeakersLoaded) {
    areSpeakersLoaded = true;
    loadSpeakers();
  }
}

async function openPicker() {
  playlistButton.disabled = true;
  try {
    // Once per visit: a long list takes Spotify a few requests
    if (!playlists.length) playlists = await callApi("GET", "/api/admin/playlists");
    picker.open(playlists, state?.playlist?.uri);
  } catch (error) {
    page.show(error.message);
  } finally {
    playlistButton.disabled = false;
  }
}

async function loadSpeakers() {
  const speakers = await callApi("GET", "/api/admin/speakers").catch(() => []);
  const names = new Set([state.speaker_name, ...speakers.map((speaker) => speaker.name)]);
  speakerSelect.replaceChildren();
  for (const name of names) {
    const isThere = speakers.some((speaker) => speaker.name === name);
    addOption(speakerSelect, name, isThere ? name : `${name} (not found)`);
  }
  speakerSelect.value = state.speaker_name;
}

async function act(method, path, body) {
  await page.run(() => callApi(method, `/api/admin/${path}`, { body }));
  refresh();
}

playButton.addEventListener("click", async () => {
  playButton.disabled = true;
  await act("POST", !state.is_on ? "start" : state.is_paused ? "resume" : "pause");
});
document.querySelector("#skip").addEventListener("click", async (event) => {
  event.target.disabled = true;
  await act("POST", "skip");
});
playlistButton.addEventListener("click", openPicker);
speakerSelect.addEventListener("change", async () => {
  await act("PUT", "speaker", { name: speakerSelect.value });
  loadSpeakers();
});
// A phone or laptop only shows up as a speaker once Spotify is open on it
speakerSelect.addEventListener("focus", loadSpeakers, { once: true });

page.start();
refresh();
setInterval(refresh, REFRESH_MS);
