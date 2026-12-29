// Request an access code. The server gives this browser a secret ticket, and the page looks here for the answer.
// So nobody has to give an email address or a phone number.
import { $, languageMenu, readJson, setText, showLanguage } from "/site.js";

const LOOK_EVERY_MS = 10_000;
const WAIT_MS = 75_000; // the free server may have to wake up first

let language = "en-IN";
let part = ""; // ask, waiting, ready, refused or free
let answer = {}; // the code and its minutes, when it is ready
let problem = false;
let ticket = localStorage.getItem("code-ticket") ?? "";
let looking = false;

const [site, words] = await Promise.all([readJson("/site.json"), readJson("/app/strings.json")]);

function draw() {
  showLanguage(language, site);
  for (const element of document.querySelectorAll("[data-text]")) setText(element, words[language][element.dataset.text]);
  for (const element of document.querySelectorAll("[data-part]")) element.hidden = !element.dataset.part.split(" ").includes(part);
  setText($("code"), answer.code ?? "");
  const minutes = answer.minutes ? words[language].minutes.replace("{minutes}", answer.minutes) : "";
  setText($("minutes"), answer.forEveryone ? site[language].openCodeText : minutes);
  setText($("error"), problem ? words[language].problem : "");
}

function show(next) {
  part = next;
  draw();
}

/** The server's answer, or null if this ticket is no longer known. */
async function request(options) {
  const response = await fetch("/api/code-request", { ...options, signal: AbortSignal.timeout(WAIT_MS) });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`The server answered ${response.status}.`);
  return response.json();
}

function forget() {
  ticket = "";
  answer = {};
  localStorage.removeItem("code-ticket");
}

async function look() {
  if (!ticket || looking || document.hidden) return;
  looking = true;
  try {
    const found = await request({ headers: { "X-Ticket": ticket } });
    problem = false;
    if (found) answer = found;
    else forget();
    show(found?.state ?? "ask");
  } catch {
    problem = true; // it looks again soon
    show("waiting");
  }
  looking = false;
}

$("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("send").disabled = true;
  try {
    const body = JSON.stringify({ name: $("name").value, about: $("who").value });
    ({ ticket } = await request({ method: "POST", headers: { "Content-Type": "application/json" }, body }));
    localStorage.setItem("code-ticket", ticket);
    problem = false;
    show("waiting");
    scrollTo({ top: 0 });
  } catch {
    problem = true;
    draw();
  }
  $("send").disabled = false;
});

$("copy").addEventListener("click", async () => {
  await navigator.clipboard.writeText(answer.code);
  setText($("copied"), words[language].copied);
});

$("use").addEventListener("click", () => {
  localStorage.setItem("code", answer.code);
  location.href = "/call/";
});

$("again").addEventListener("click", () => {
  forget();
  show("ask");
  $("name").focus();
});

language = languageMenu((choice) => {
  language = choice;
  setText($("copied"), "");
  draw();
});
draw();

if (ticket) {
  await look();
} else {
  // The server may have one code for every visitor, and a server of your own may work without codes.
  const health = await readJson("/api/health").catch(() => null);
  if (health?.open_code) answer = { code: health.open_code, forEveryone: true };
  show(answer.code ? "ready" : health && !health.needs_code ? "free" : "ask");
}
setInterval(() => part === "waiting" && look(), LOOK_EVERY_MS);
document.addEventListener("visibilitychange", () => part === "waiting" && look());
