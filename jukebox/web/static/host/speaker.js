// Makes the TV page a Spotify speaker, with Spotify's player for web pages. It needs the browser's DRM (Widevine, in
// the Pi's Chromium). It tells the jukebox what plays, so the jukebox doesn't need to keep asking Spotify
import { callApi } from "/assets/guest/party.js";

const SPEAKER_NAME = "Woonkamer";
const REPORT_MS = 4000;
const RETRY_MS = 15_000;

let deviceId = null;

const wait = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));

async function fetchToken() {
  try {
    return (await callApi("GET", "/api/speaker/token")).access_token;
  } catch (error) {
    console.warn("No Spotify speaker yet:", error.message);
    return null;
  }
}

function toSong(track) {
  const images = [...track.album.images].sort((a, b) => (b.width ?? 0) - (a.width ?? 0));
  return {
    uri: track.uri,
    name: track.name,
    artists: track.artists.map((artist) => artist.name),
    image_url: images[0]?.url ?? null,
    duration_ms: track.duration_ms,
  };
}

async function report(state) {
  if (!deviceId) return;
  const track = state?.track_window.current_track;
  const body = {
    device_id: deviceId,
    is_active: Boolean(state),
    song: track ? toSong(track) : null,
    is_playing: Boolean(state) && !state.paused,
    progress_ms: Math.max(0, Math.round(state?.position ?? 0)),
  };
  await callApi("POST", "/api/speaker/report", { body }).catch((error) => console.warn("Report failed:", error.message));
}

window.onSpotifyWebPlaybackSDKReady = async () => {
  // Until the host logged in to Spotify
  while (!(await fetchToken())) await wait(RETRY_MS);
  const player = new Spotify.Player({
    name: SPEAKER_NAME,
    volume: 1,
    getOAuthToken: async (giveToken) => giveToken(await fetchToken()),
  });
  for (const event of ["initialization_error", "authentication_error", "account_error", "playback_error"]) {
    player.addListener(event, ({ message }) => console.warn(`Spotify speaker, ${event}: ${message}`));
  }
  player.addListener("ready", ({ device_id: id }) => {
    deviceId = id;
    console.info("Spotify speaker is ready");
  });
  player.addListener("not_ready", () => {
    deviceId = null;
  });
  player.addListener("player_state_changed", report);
  player.connect();
  setInterval(async () => report(await player.getCurrentState()), REPORT_MS);
  setInterval(() => deviceId || player.connect(), RETRY_MS);
};

const script = document.createElement("script");
script.src = "https://sdk.scdn.co/spotify-player.js";
script.addEventListener("error", () => setTimeout(() => location.reload(), RETRY_MS));
document.head.append(script);
