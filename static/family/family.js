// Plays a saved run of a made-up call on two phones. The visitor is the guardian. "python -m app.family_call" makes it.
import { $, LANGUAGES, browserCode, languageMenu, loadType, readJson, setList, setText, showLanguage } from "/site.js";

const TICK_MS = 200;
const CALL = "call.wav"; // the call is in Hindi

const [run, page, site, words, guardian, scams] = await Promise.all([
  readJson("run.json"),
  readJson("strings.json"),
  readJson("/site.json"),
  readJson("/strings.json"), // the words of the protected phone
  readJson("/guardian/strings.json"), // and of the guardian's phone
  readJson("/scams.json"),
]);

// What the page shows. Change these values, then call render().
let language = languageMenu((choice) => {
  language = choice;
  render();
});
let hers = "hi-IN"; // the mother's language
let stage = "intro"; // intro, call, warned or end
let now = 0; // seconds since the call began
let choice = null; // true for "It is a scam", false for "It looks fine"
let chosenAt = 0;
let failed = false; // the sound did not play, so the page shows the call without it

const player = new Audio();
let ticker = null;
let silentSince = null; // when the clock began to run without the sound

const readyAt = (step) => step.at + step.ms / 1000; // when the phone gets the answer
const last = run.steps.at(-1); // the clip that turns the call red
const sureAt = readyAt(last);
/** The latest answer from the server, or nothing in the first seconds. */
const step = () => run.steps.findLast((one) => readyAt(one) <= now);
const isRed = () => choice === true || step() === last;
const fill = (text, names) => text.replace(/\{(\w+)\}/g, (_, name) => names[name] ?? "");

function render() {
  document.body.dataset.stage = stage;
  document.body.toggleAttribute("data-live", stage === "call" || stage === "warned"); // no button sounds over the voices
  showLanguage(language, site);
  for (const element of document.querySelectorAll("[data-text]")) setText(element, page[language][element.dataset.text]);
  setText($("start"), stage === "intro" ? page[language].start : site[language].replay);
  setText($("error"), failed ? words[language].voiceFailed.split(/(?<=[.!?।])\s+/)[0] : "");
  renderHers();
  renderYours();
  $("end").hidden = stage !== "end";
  if (stage === "end") {
    const seconds = Math.max(1, Math.round(sureAt - chosenAt));
    const key = choice === null ? "endAlone" : choice ? "endScam" : "endFine";
    setText($("result"), fill(page[language][key], { seconds }));
  }
}

/** The phone next to the call, in the mother's language. */
function renderHers() {
  const say = words[hers];
  const names = { name: page[hers].daughter };
  const level = isRed() ? "high" : (step()?.risk.level ?? "listening");
  $("hers").dataset.view = level;
  $("hers").querySelector(".screen").lang = browserCode(hers);
  loadType(LANGUAGES[hers][1]);
  loadType(LANGUAGES[language][1]); // the page itself keeps its own type
  setText($("caller"), site[hers].unknown);
  setText($("time"), `0:${String(Math.floor(now)).padStart(2, "0")}`);
  setText($("headline"), say[level]);

  // If the app is sure by itself, its own warning comes first, as on the real page.
  const asked = level === "medium" || choice === true;
  const answer = choice === null ? "guardianAsked" : choice ? "guardianScam" : "guardianFine";
  setText($("guardian-says"), asked ? fill(say[answer], names) : "");
  const question = level === "medium" && step().risk.ask;
  $("ask").hidden = !question;
  setText($("say-this"), say.sayThis);
  setText($("question"), question ? scams.questions[question.id][hers] : "");
  setList($("advice"), level === "high" ? say.highAdvice : level === "medium" ? say.mediumAdvice : []);
  $("call-you").hidden = level !== "high" || stage === "end";
  setText($("call-you").querySelector("span"), fill(say.callName, names));

  const line = stage === "call" && run.lines.findLast(({ start }) => start <= now);
  setText($("saying"), line ? line.text : "");
  $("saying").dataset.who = line ? line.who : "";
}

/** The guardian's phone, in the visitor's language. */
function renderYours() {
  const say = guardian[language];
  const ward = page[language].mother;
  const latest = run.steps.indexOf(step());
  const asked = latest >= run.asked;
  const red = asked && isRed();
  const calling = stage === "end";
  $("yours").dataset.view = !asked || calling ? "idle" : red ? "high" : "medium";
  $("yours").toggleAttribute("data-calling", calling);
  $("quiet").hidden = asked && !calling;
  setText($("yours").querySelector(".person"), [...new Intl.Segmenter().segment(ward)][0].segment);
  setText($("quiet-title"), calling ? page[language].calling : fill(say.readyTitle, { ward }));
  setText($("quiet-about"), calling ? "" : say.readyAbout);
  $("alert").hidden = $("read").hidden = !asked || calling;
  if (!asked) return;

  const { summary, lines } = run.guardian[language];
  setText($("alert-title"), fill(red ? say.redTitle : say.askTitle, { ward }));
  const said = choice ? "saidScam" : red ? "redAbout" : choice === false ? "saidFine" : "";
  setText($("said"), said && fill(say[said], { ward }));
  setText($("decide"), say.decide);
  $("decide").hidden = red || choice === false;
  $("choices").hidden = red;
  setText($("scam"), say.scam);
  setText($("fine"), say.fine);
  $("fine").setAttribute("aria-pressed", choice === false);
  setText($("so-far"), say.summary);
  setText($("summary"), summary);
  setText($("script"), say.script);
  if (setList($("lines"), lines.slice(0, latest - run.asked + 1))) $("lines").scrollTop = $("lines").scrollHeight;
  setText($("signs-title"), say.signs);
  setList($("signs"), step().risk.reasons.map((reason) => words[language].reasons[reason] ?? reason));
}

/** On a small screen only one phone fits, so show the one where something happens. */
function show(id) {
  if (matchMedia("(min-width: 60rem)").matches) return;
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  $(id).scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" });
}

async function start() {
  stop();
  stage = "call";
  now = 0;
  choice = null;
  failed = false;
  silentSince = null;
  player.src = CALL;
  render();
  show("hers");
  try {
    await player.play();
  } catch {
    failed = true;
    silentSince = performance.now();
  }
  clearInterval(ticker); // two quick clicks must not start two clocks
  ticker = setInterval(tick, TICK_MS);
}

function stop() {
  clearInterval(ticker);
  player.pause();
}

function tick() {
  const wasAsked = run.steps.indexOf(step()) >= run.asked;
  if (player.ended) silentSince ??= performance.now() - run.seconds * 1000; // the last answer comes after the last word
  now = silentSince === null ? player.currentTime : (performance.now() - silentSince) / 1000;
  if (isRed()) return warn();
  render();
  if (!wasAsked && run.steps.indexOf(step()) >= run.asked) {
    navigator.vibrate?.(300);
    show("yours");
  }
}

/** The mother's phone turns red and speaks in her daughter's voice. */
function warn() {
  stop();
  stage = "warned";
  render();
  show("hers");
  speak(hers);
}

/** Plays a warning in the daughter's voice, or "asha": the text that she read aloud. */
function speak(name) {
  player.src = `${name}.mp3`;
  player.play().catch(() => {}); // the same words are on the screen
}

$("start").addEventListener("click", start);
$("again").addEventListener("click", start);
$("scam").addEventListener("click", () => {
  choice = true;
  chosenAt = now;
  warn();
});
$("fine").addEventListener("click", () => {
  choice = false;
  render();
});
$("call-you").addEventListener("click", () => {
  player.pause();
  stage = "end";
  render();
  show("yours");
  $("end").focus({ preventScroll: true });
});
$("hear-recording").addEventListener("click", () => speak("asha"));
$("hear-warning").addEventListener("click", () => speak(hers));

$("her-language").replaceChildren(...Object.entries(LANGUAGES).map(([code, [name]]) => new Option(name, code)));
$("her-language").value = hers;
$("her-language").addEventListener("change", ({ target }) => {
  hers = target.value;
  render();
  if (stage === "warned") speak(hers);
});
render();
$("start").disabled = false;
