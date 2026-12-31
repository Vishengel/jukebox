import { createPill, PartyPage } from "./party.js";

// The page is at /<party code>/, and so is the rest
const BASE_PATH = `/${location.pathname.split("/")[1]}`;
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

let page = null;

function openParty() {
  document.querySelector("#change-name").replaceChildren(createPill(localStorage.getItem(NAME_KEY)));
  showPage("party");
  if (page) return;
  page = new PartyPage({
    basePath: BASE_PATH,
    headers: { "X-Guest-Id": getGuestId() },
    getGuest: () => localStorage.getItem(NAME_KEY),
    onGone: () => showPage("scan"),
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

if (localStorage.getItem(NAME_KEY)) openParty();
else askName();
