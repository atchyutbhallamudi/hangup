import { $, LANGUAGES, browserCode, languageMenu, newsSource, readJson, setList, setText, showLanguage, showOpenCode, showWords } from "/site.js";
import { isNew, renderTour, resumeTour, startTour } from "/tour.js";

const LINE_MS = 3200; // how long each line of the practice call stays on screen
const SCAMS_AT_FIRST = 6; // the others show after a press
const CLIP_SECONDS = 8; // the app checks a call every 8 seconds, so each line moves the call's clock this much

const [site, words, scams, call, reported, health] = await Promise.all([
  readJson("/site.json"),
  readJson("/strings.json"),
  readJson("/scams.json"),
  readJson("/practice/call.json"), // a made-up call with the app's real answers
  readJson("/api/scams").catch(() => []),
  readJson("/api/health").catch(() => ({})),
]);

// What the page shows. Change these values, then call render().
let language = "en-IN";
let said = 0; // how many lines of the practice call the caller has said
let showing = 0; // changes when the call starts again, so the old one stops
let voice = ""; // the language of the warning that is playing
let allScams = false;

const player = new Audio();
const reel = $("reel");
const slides = [...reel.children];
const films = slides.map((slide) => slide.querySelector("video"));
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const scamName = (id, english) => scams.names[id]?.[language] ?? english;

function render() {
  showLanguage(language, site);
  showWords(language, scams);
  for (const element of document.querySelectorAll("[data-text]")) setText(element, words[language][element.dataset.text]);
  for (const list of document.querySelectorAll("[data-advice]")) setList(list, words[language][list.dataset.advice]);
  renderCall();
  renderVoices();
  renderScams();
  renderTour(site[language]);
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
  $("all").hidden = allScams || reported.length <= SCAMS_AT_FIRST;
  $("scams").replaceChildren(
    ...reported.slice(0, allScams ? undefined : SCAMS_AT_FIRST).map((scam) => {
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
    pauseFilms();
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
$("all").addEventListener("click", () => {
  allScams = true;
  renderScams();
  $("scams").children[SCAMS_AT_FIRST].querySelector("a")?.focus({ preventScroll: true });
});

const PLAY = '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path class="play" d="M8 5.5v13l10.5-6.5z" /><path class="stop" d="M7 7h10v10H7z" /></svg>';
for (const [code, [name]] of Object.entries(LANGUAGES)) {
  const button = Object.assign(document.createElement("button"), { type: "button", value: code, lang: browserCode(code) });
  button.innerHTML = PLAY;
  button.append(name);
  button.addEventListener("click", () => speak(code));
  $("voices").append(button);
}

/** Plays a video from this second on. The browser can refuse, and then its own play button is there. */
function watch(film, from = film.currentTime) {
  film.currentTime = from;
  film.play().catch(() => {});
}

function pauseFilms(except) {
  for (const film of films) if (film !== except) film.pause();
}

/** Scrolls the page so that the whole of this video is on the screen. */
function showFilms(place = 0) {
  slideTo(place);
  const { top, height } = films[place].getBoundingClientRect(); // only up and down: slideTo moves the row
  const header = document.querySelector(".top").offsetHeight;
  scrollBy({ top: top + height / 2 - (innerHeight + header) / 2, behavior: calm ? "auto" : "smooth" });
}

/** The slide at the left edge. At the end of the row it is the last one, even when it did not get that far. */
function slideNow() {
  if (reel.scrollLeft >= reel.scrollWidth - reel.clientWidth - 2 && reel.scrollLeft > 2) return slides.length - 1;
  const left = (slide) => Math.abs(slide.offsetLeft - slides[0].offsetLeft - reel.scrollLeft);
  return slides.indexOf(slides.toSorted((a, b) => left(a) - left(b))[0]);
}

function slideTo(place) {
  reel.scrollTo({ left: slides[place].offsetLeft - slides[0].offsetLeft, behavior: calm ? "auto" : "smooth" });
}

function renderReel() {
  const place = slideNow();
  $("before").disabled = place === 0;
  $("after").disabled = place === slides.length - 1;
  // On a small screen the slides are not equally high, so the row follows the one in view.
  const small = matchMedia("(max-width: 47.99rem)").matches;
  const { paddingTop, paddingBottom } = getComputedStyle(reel);
  reel.style.height = small ? `${slides[place].offsetHeight + parseFloat(paddingTop) + parseFloat(paddingBottom)}px` : "";
}

function renderFilms() {
  document.body.toggleAttribute("data-live", films.some((film) => !film.paused)); // no button sounds over the call
  for (const [place, film] of films.entries()) {
    if (!film.paused) slides[place].querySelector(".play").hidden = film.controls = true;
    const steps = [...slides[place].querySelectorAll(".steps button")];
    const now = film.currentTime > 0 && steps.findLast((step) => film.currentTime >= Number(step.value) - 0.05);
    for (const step of steps) step.setAttribute("aria-current", step === now ? "step" : "false");
  }
}

for (const [place, film] of films.entries()) {
  // One large button until the video has started. Without this script, the browser's own controls stay.
  const play = slides[place].querySelector(".play");
  film.controls = play.hidden = false;
  play.addEventListener("click", () => watch(film));
  for (const step of slides[place].querySelectorAll(".steps button")) step.addEventListener("click", () => watch(film, Number(step.value)));
  film.addEventListener("play", () => {
    pauseFilms(film);
    player.pause();
    silence();
  });
  for (const change of ["play", "pause", "ended", "timeupdate", "seeked"]) film.addEventListener(change, renderFilms);
}
films[0].addEventListener("ended", resumeTour);

for (const [place, link] of [$("see"), $("see-full")].entries()) {
  link.addEventListener("click", (event) => {
    event.preventDefault(); // the link shows the section, but the whole video must fit on the screen
    showFilms(place);
    watch(films[place], 0);
  });
}
$("before").addEventListener("click", () => slideTo(slideNow() - 1));
$("after").addEventListener("click", () => slideTo(slideNow() + 1));
reel.addEventListener("scroll", renderReel, { passive: true });
for (const slide of slides) new ResizeObserver(renderReel).observe(slide);
$("around").addEventListener("click", () => startTour());

language = languageMenu((choice) => {
  language = choice;
  render();
});
showOpenCode(health.open_code);
render();
if (location.hash === "#watch") showFilms(); // the words above it have only arrived now
else if (isNew()) setTimeout(startTour, 700); // first a look at the page, then the arrows

// Without motion, show how the call ends. Otherwise play it once, when it comes into view.
if (calm) {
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
