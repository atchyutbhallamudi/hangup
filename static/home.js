import { $, LANGUAGES, browserCode, languageMenu, newsSource, readJson, setText, showLanguage, showWords } from "/site.js";

const LINE_MS = 3200; // how long each line of the practice call stays on screen
const CLIP_SECONDS = 8; // the app checks a call every 8 seconds, so each line moves the call's clock this much

const [site, words, scams, call, reported] = await Promise.all([
  readJson("/site.json"),
  readJson("/strings.json"),
  readJson("/scams.json"),
  readJson("/practice/call.json"), // a made-up call with the app's real answers
  readJson("/api/scams").catch(() => []),
]);

// What the page shows. Change these values, then call render().
let language = "en-IN";
let said = 0; // how many lines of the practice call the caller has said
let showing = 0; // changes when the call starts again, so the old one stops
let voice = ""; // the language of the warning that is playing

const player = new Audio();
const scamName = (id, english) => scams.names[id]?.[language] ?? english;

function render() {
  showLanguage(language, site);
  showWords(language, scams);
  for (const element of document.querySelectorAll("[data-text]")) setText(element, words[language][element.dataset.text]);
  renderCall();
  renderVoices();
  renderScams();
}

function renderCall() {
  const { risk, transcript = "" } = call[said - 1] ?? {};
  const view = risk?.level ?? "listening";
  $("call").dataset.view = view;
  setText($("time"), `0:${String(said * CLIP_SECONDS).padStart(2, "0")}`);
  setText($("headline"), words[language][view]);
  const question = risk?.ask && scams.questions[risk.ask.id][language];
  const match = risk?.match && scamName(risk.match.id, risk.match.name);
  setText($("detail"), question ? `${words[language].sayThis}: “${question}”` : (match ?? ""));
  addNew($("lines"), transcript ? transcript.split("\n") : []);
  addNew($("signs"), (risk?.reasons ?? []).map((reason) => words[language].reasons[reason] ?? reason));
}

/** Keeps the lines that are already there, so only a new one fades in. */
function addNew(list, lines) {
  if (list.children.length > lines.length) list.replaceChildren();
  lines.forEach((line, place) => setText(list.children[place] ?? list.appendChild(document.createElement("li")), line));
  // When the list is full, whole lines leave from the top.
  for (const line of list.children) line.hidden = false;
  for (const line of list.children) line.hidden = list.scrollHeight > list.clientHeight;
}

function renderVoices() {
  for (const button of $("voices").children) button.setAttribute("aria-pressed", button.value === voice);
}

function renderScams() {
  $("scams").replaceChildren(
    ...reported.map((scam) => {
      const item = document.createElement("li");
      const entry = document.createElement(scam.url ? "a" : "p");
      entry.append(scamName(scam.id, scam.name));
      if (scam.url) {
        Object.assign(entry, { href: scam.url, target: "_blank", rel: "noopener noreferrer" });
        entry.append(Object.assign(document.createElement("small"), { textContent: newsSource(scam, language) }));
      }
      item.append(entry);
      return item;
    }),
  );
}

async function playCall() {
  const mine = ++showing;
  for (said = 0; said <= call.length; said++) {
    renderCall();
    if (said === call.length) return;
    await new Promise((done) => setTimeout(done, said ? LINE_MS : LINE_MS / 4));
    if (mine !== showing) return;
  }
}

/** Plays the warning in a language, or stops it if it is already playing. */
function speak(wanted) {
  player.pause();
  voice = voice === wanted ? "" : wanted;
  if (voice) {
    player.src = `/practice/${voice}.mp3`;
    player.play().catch(silence);
  }
  renderVoices();
}

function silence() {
  voice = "";
  renderVoices();
}

player.addEventListener("ended", silence);
$("hear").addEventListener("click", () => speak(language));
$("replay").addEventListener("click", playCall);

const PLAY = '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path class="play" d="M8 5.5v13l10.5-6.5z" /><path class="stop" d="M7 7h10v10H7z" /></svg>';
for (const [code, [name]] of Object.entries(LANGUAGES)) {
  const button = Object.assign(document.createElement("button"), { type: "button", value: code, lang: browserCode(code) });
  button.innerHTML = PLAY;
  button.append(name);
  button.addEventListener("click", () => speak(code));
  $("voices").append(button);
}

language = languageMenu((choice) => {
  language = choice;
  render();
});
render();

// Without motion, show how the call ends. Otherwise play it once, when it comes into view.
if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
  said = call.length;
  render();
} else {
  const watcher = new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) return;
    watcher.disconnect();
    playCall();
  }, { threshold: 0.4 });
  watcher.observe($("call"));
}
