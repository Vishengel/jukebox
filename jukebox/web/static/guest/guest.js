import { createPill, PartyPage } from "/static/guest/party.js";

const CODE_KEY = "jukebox-code";
const NAME_KEY = "jukebox-name";
const ID_KEY = "jukebox-guest-id";

function showPage(id) {
  for (const page of document.querySelectorAll("main")) page.hidden = page.id !== id;
}

function getGuestId() {
  let guestId = localStorage.getItem(ID_KEY);
  if (!guestId) {
    guestId = Array.from(crypto.getRandomValues(new Uint8Array(12)), (byte) => byte.toString(16).padStart(2, "0")).join("");
    localStorage.setItem(ID_KEY, guestId);
  }
  return guestId;
}

if (location.hash.length > 1) {
  localStorage.setItem(CODE_KEY, location.hash.slice(1));
  // So the code isn't in a screenshot or a shared link by accident
  history.replaceState(null, "", location.pathname);
}
const code = localStorage.getItem(CODE_KEY);
let page = null;

function openParty() {
  document.querySelector("#change-name").replaceChildren(createPill(localStorage.getItem(NAME_KEY)));
  showPage("party");
  if (page) return;
  page = new PartyPage({
    headers: { "X-Party-Code": code, "X-Guest-Id": getGuestId() },
    getGuest: () => localStorage.getItem(NAME_KEY),
    onUnauthorized: () => showPage("scan"),
  });
  page.start();
}

function askName() {
  const input = document.querySelector("#name");
  input.value = localStorage.getItem(NAME_KEY) ?? "";
  showPage("join");
  input.focus();
}

document.querySelector("#join form").addEventListener("submit", (event) => {
  event.preventDefault();
  const name = document.querySelector("#name").value.trim();
  if (!name) return;
  localStorage.setItem(NAME_KEY, name);
  openParty();
});
document.querySelector("#change-name").addEventListener("click", askName);

if (!code) showPage("scan");
else if (localStorage.getItem(NAME_KEY)) openParty();
else askName();
