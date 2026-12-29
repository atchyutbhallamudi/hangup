import { $, languageMenu, newsSource, readJson, setList, setText, showLanguage, showOpenCode, showWords } from "/site.js";

const CLIP_MS = 8000; // Sarvam accepts clips of up to 30 seconds
const QUIET_CLIPS = 2; // this many clips in a row without words means we cannot hear the call
const PRACTICE_STEP_MS = 5000; // how long each line of the practice call stays on screen
const QUESTION_MS = 30_000; // time to read a question to the caller before it may change
const GUARDIAN_MS = 2500; // how often to ask what the guardians said
const MOST_GUARDIANS = 2;
const METER_BARS = 24;

let site = {}; // words that several pages share, from site.json
let strings = {}; // page wording for each language, from strings.json
let scams = {}; // the names of reported scams and the questions to ask, from scams.json
let language = languageMenu((choice) => {
  language = choice;
  if (strings[language]) render();
});

// What the page shows. Change these values, then call render().
let risk = null;
let match = null; // the reported scam that this call looks like, with sure: false while it is only a guess
let question = null; // { id, text, since }: a safe question for the caller
let dodged = false; // the caller avoided the question
let transcript = "";
let quietClips = 0;
let error = null; // { key, detail }: key is a sentence in strings.json, detail is technical English
let practising = false; // the practice call is on screen
let needsCode = false; // this server only checks calls for people with an access code
let code = localStorage.getItem("code") ?? "";
let guardians = null; // the people linked to this phone, or null if this server has no guardians
let invitation = null; // { link, qr } while the QR code is on screen
let copied = false;
let guardianSays = null; // { answer, name }: asked, fine, scam or nobody

let stream = null;
let ears = null; // measures how loud the call is, for the meter
let recorder = null;
let player = null;
let wakeLock = null;
let warned = false;
let prepared = null; // { language, sound }: the warning, fetched before it is needed
let speaking = false; // a warning is on its way, so do not ask for a second one
let callId = ""; // tells the guardians' phones which call this is
let session = 0; // changes on every start and stop, so late replies are ignored
let queue = Promise.resolve(); // clips are analysed one at a time, in order

// A secret that only this phone knows. Whoever has it can add and remove its guardians.
function phoneKey() {
  if (!localStorage.getItem("phoneKey")) localStorage.setItem("phoneKey", randomId(32));
  return localStorage.getItem("phoneKey");
}

const randomId = (bytes) =>
  Array.from(crypto.getRandomValues(new Uint8Array(bytes)), (byte) => byte.toString(16).padStart(2, "0")).join("");

async function api(path, options = {}) {
  const headers = { ...options.headers, "X-Access-Code": code, "X-Phone-Key": phoneKey() };
  const response = await fetch(path, { ...options, headers }).catch(() => {
    throw new Error("Cannot reach the server.");
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof body.detail === "string" ? body.detail : "The server could not answer.";
    throw Object.assign(new Error(detail), { status: response.status });
  }
  return body;
}

const isRefusal = ({ status }) => status === 401 || status === 429;

function explain(problem) {
  if (problem.status === 401) {
    forgetCode();
    return { key: "codeWrong" };
  }
  return problem.status === 429 ? { key: "limitReached" } : { key: "problem", detail: problem.message };
}

function forgetCode() {
  code = "";
  localStorage.removeItem("code");
}

const postJson = (path, data) =>
  api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });

function currentView() {
  if (guardianSays?.answer === "scam") return "high";
  if (risk && (transcript || risk.level !== "low")) return risk.level;
  return stream || practising ? "listening" : "idle";
}

/** Takes in a new result, or null when a call starts or ends. */
function setRisk(next) {
  risk = next;
  if (!risk) {
    match = question = null;
    dodged = false;
  }
  dodged ||= Boolean(risk?.dodged);
  const { level, match: found, ask } = risk ?? {};
  if (found && (level === "high" || !match?.sure)) match = { ...found, sure: level === "high" };
  if (ask && !(question && (ask.id === question.id || Date.now() - question.since < QUESTION_MS))) {
    question = { ...ask, since: Date.now() };
  }
}

function render() {
  const words = strings[language];
  const view = currentView();
  const percent = Math.round((risk?.score ?? 0) * 100);
  const asking = view === "medium" && question;
  const reasons = (risk?.reasons ?? []).map((reason) => words.reasons[reason] ?? reason);
  if (dodged) reasons.unshift(words.avoided);
  const locked = needsCode && !code;
  const cannotHear = stream && quietClips >= QUIET_CLIPS && view !== "high";

  showLanguage(language, site);
  showWords(language, scams);
  document.body.dataset.view = view;
  document.body.toggleAttribute("data-live", Boolean(stream) || practising);
  // Leaving this page during a call would stop the listening.
  document.querySelectorAll(".home").forEach((link) => (link.inert = Boolean(stream)));
  document.querySelectorAll("[data-text]").forEach((element) => setText(element, words[element.dataset.text]));

  $("hearing").hidden = !stream;
  setText($("headline"), words[view]);
  setList($("steps"), view === "idle" ? words.steps : []);
  renderMatch(words, view);
  $("ask").hidden = !asking;
  setText($("question"), asking ? inLanguage(scams.questions, question.id, question.text) : "");
  setList($("advice"), [...(asking ? [words.ifTheyRefuse] : []), ...(words[`${view}Advice`] ?? [])]);
  $("risk").hidden = view === "idle" || view === "listening";
  $("bar").style.width = `${percent}%`;
  setText($("score"), `${words.risk} ${percent}%`);
  setText($("guardian-says"), guardianWords(view));
  $("why").hidden = !reasons.length;
  $("said").hidden = view === "idle" && !transcript;
  setList($("reasons"), reasons);

  const lastLine = transcript && `\n“${transcript.split("\n").at(-1)}”`; // so visitors can follow the practice call
  setText($("hint"), practising ? words.practiceNote + lastLine : cannotHear ? words.cannotHear : "");
  renderFamily(words, view);
  setText($("error"), error ? [words[error.key], error.detail].filter(Boolean).join(" ") : "");
  setText($("toggle"), stream ? words.stop : words.start);
  $("toggle").disabled = false;
  $("toggle").hidden = locked || practising;
  $("code-form").hidden = !locked || practising;
  $("change-code").hidden = !needsCode || locked || practising || Boolean(stream);
  setText($("practice"), practising ? words.practiceEnd : words.practice);
  $("practice").hidden = Boolean(stream);
  $("practice").classList.toggle("second", !locked || practising); // the main button for a visitor without a code
  $("tester").hidden = locked || practising || Boolean(stream);
  $("tools").hidden = practising || Boolean(stream) || !scams.letter;
  $("guardians").hidden = !guardians || locked || practising || Boolean(stream);
  if (guardians) renderGuardians(words);
  $("check").disabled = Boolean(stream);

  if ($("transcript").textContent !== (transcript || words.transcriptEmpty)) {
    $("transcript").textContent = transcript || words.transcriptEmpty;
    $("transcript").scrollTop = $("transcript").scrollHeight;
  }
}

/** After a scam call, the most important thing is to talk to somebody you trust. So that is one tap away. */
function renderFamily(words, view) {
  const people = view === "high" && !practising ? (guardians ?? []).filter(({ phone }) => phone) : [];
  const shown = JSON.stringify([language, people]);
  if ($("family").dataset.shown === shown) return;
  $("family").dataset.shown = shown;
  $("family").replaceChildren(
    ...people.map(({ name, phone }) => {
      const link = Object.assign(document.createElement("a"), { className: "lift", href: `tel:${phone}` });
      link.innerHTML = $("phone-icon").innerHTML;
      link.append(words.callName.replace("{name}", name));
      return link;
    }),
  );
}

/** Words from scams.json. A scam that is newer than this page only has its English name. */
const inLanguage = (group, id, english) => group?.[id]?.[language] ?? english;

function renderMatch(words, view) {
  $("match").hidden = !match || (view !== "medium" && view !== "high");
  if ($("match").hidden) return;
  setText($("match-label"), match.sure ? words.knownScam : words.couldBe);
  setText($("match-name"), inLanguage(scams.names, match.id, match.name));
  $("match-source").hidden = !match.url;
  if (!match.url) return;
  const link = $("match-source").querySelector("a");
  setText(link, newsSource(match, language));
  if (stream) link.removeAttribute("href"); // leaving this page during a call could stop the listening
  else link.href = match.url;
}

function guardianWords(view) {
  if (!guardianSays) return "";
  const { answer, name } = guardianSays;
  if (answer === "fine" && view === "high") return ""; // the app's own red warning comes first
  const key = { asked: "guardianAsked", fine: "guardianFine", scam: "guardianScam", nobody: "guardianNobody" }[answer];
  return strings[language][key].replace("{name}", name);
}

function renderGuardians(words) {
  const shown = JSON.stringify([language, guardians]);
  if ($("guardian-list").dataset.shown !== shown) {
    $("guardian-list").dataset.shown = shown;
    $("guardian-list").replaceChildren(
      ...guardians.map(({ id, name, alerts }) => {
        const item = Object.assign(document.createElement("li"), { textContent: name });
        const note = Object.assign(document.createElement("small"), { textContent: alerts ? "" : words.guardianNoAlerts });
        const remove = Object.assign(document.createElement("button"), { textContent: words.guardianRemove });
        remove.className = "second";
        remove.setAttribute("aria-label", `${words.guardianRemove}: ${name}`);
        remove.addEventListener("click", () => removeGuardian(id));
        item.append(note, remove);
        return item;
      }),
    );
  }
  $("guardian-form").hidden = guardians.length >= MOST_GUARDIANS || Boolean(invitation);
  $("invitation").hidden = !invitation;
  setText($("guardian-copied"), copied ? words.guardianCopied : "");
}

async function loadGuardians() {
  if (!guardians || (needsCode && !code)) return;
  const before = guardians.length;
  ({ guardians } = await api("/api/guardians"));
  if (guardians.length > before) invitation = null; // they scanned it
}

async function refreshGuardians() {
  await loadGuardians().catch(() => {}); // the list is not worth an error message
  render();
}

/** Shows a new guardian as soon as they have used the invitation. */
async function waitForGuardian() {
  const mine = invitation;
  while (invitation === mine) {
    await new Promise((done) => setTimeout(done, GUARDIAN_MS));
    if (invitation === mine && !document.hidden) await refreshGuardians();
  }
}

async function removeGuardian(id) {
  try {
    await api(`/api/guardians/${id}`, { method: "DELETE" });
    await loadGuardians();
    error = null;
  } catch (problem) {
    error = explain(problem);
  }
  render();
}

function drawQr(rows) {
  const squares = rows.flatMap((row, y) => [...row].map((dark, x) => (dark === "1" ? `M${x} ${y}h1v1h-1z` : "")));
  const size = rows.length + 8; // cameras need an empty border of 4 squares
  $("qr").setAttribute("viewBox", `-4 -4 ${size} ${size}`);
  $("qr").firstElementChild.setAttribute("d", squares.join(""));
}

/** Takes in what the guardians said. If one of them says it is a scam, that stays until the next call. */
async function hearGuardians(answer, clipSession) {
  if (guardianSays?.answer !== "scam") guardianSays = answer ?? guardianSays;
  render();
  if (guardianSays?.answer === "scam" && !warned) await speakWarning(clipSession);
}

async function watchGuardians(clipSession) {
  while (clipSession === session) {
    await new Promise((done) => setTimeout(done, GUARDIAN_MS));
    if (clipSession !== session || !guardianSays || guardianSays.answer === "scam") continue;
    try {
      const answer = (await api(`/api/calls/${callId}`)).guardians;
      if (clipSession === session) await hearGuardians(answer, clipSession);
    } catch {
      // The next clip brings the answer too.
    }
  }
}

/** Fetches the warning at the start of a call. It may be in a guardian's own voice, so ask every time. */
function prepareWarning() {
  const sound = postJson("/api/warning", { language }).then(({ audio }) => audio);
  const mine = (prepared = { language, sound });
  sound.catch(() => {
    if (prepared === mine) prepared = null; // so it is fetched again when it is needed
  });
}

async function speakWarning(clipSession) {
  const mute = (muted) => stream?.getAudioTracks().forEach((track) => (track.enabled = !muted));
  if (speaking) return;
  speaking = true;
  try {
    // The language can change during a call. If this fails, the next clip tries again.
    if (prepared?.language !== language) prepareWarning();
    const audio = await prepared.sound;
    if (clipSession !== session) return;
    warned = true;
    if (!audio) return; // practice mode has no sound
    player = new Audio(`data:audio/wav;base64,${audio}`);
    player.onended = player.onerror = () => mute(false);
    mute(true); // do not analyse our own warning
    await player.play();
  } catch {
    if (clipSession !== session) return;
    mute(false);
    error = { key: "voiceFailed" };
  } finally {
    speaking = false;
  }
}

async function analyseClip(blob, clipSession) {
  if (clipSession !== session) return;
  try {
    const form = new FormData();
    form.append("file", blob, "clip");
    form.append("history", transcript);
    form.append("call", callId);
    const result = await api("/api/analyze", { method: "POST", body: form });
    if (clipSession !== session) return;
    transcript = result.transcript;
    quietClips = result.text ? 0 : quietClips + 1;
    error = null;
    // Once a call looks like a scam, keep the warning up until the next call.
    if (risk?.level !== "high" || result.risk.level === "high") setRisk(result.risk);
    render(); // show the warning before trying to play it
    if (risk.level === "high" && !warned) await speakWarning(clipSession);
    if (clipSession !== session) return;
    await hearGuardians(result.guardians, clipSession);
  } catch (problem) {
    if (clipSession !== session) return;
    if (isRefusal(problem)) {
      // The minutes ran out during a call. If it is already red, still speak the warning.
      if (risk?.level === "high" && !warned) await speakWarning(clipSession);
      if (clipSession !== session) return;
      stop({ keepVoice: true });
    }
    error = explain(problem);
  }
  render();
}

// Each clip is a complete recording, so the server can read it on its own.
function recordClip() {
  const clipSession = session;
  const current = new MediaRecorder(stream);
  recorder = current;
  current.ondataavailable = ({ data }) => {
    if (data.size) queue = queue.then(() => analyseClip(data, clipSession));
  };
  current.onstop = () => {
    if (stream?.active && clipSession === session) recordClip();
  };
  current.start();
  setTimeout(() => current.state === "recording" && current.stop(), CLIP_MS);
}

/** Moves the meter with the real sound, so the person can see that the phone hears the call. */
function listenToLoudness() {
  try {
    const context = new AudioContext();
    const analyser = new AnalyserNode(context, { fftSize: 256, smoothingTimeConstant: 0.7 });
    new MediaStreamAudioSourceNode(context, { mediaStream: stream }).connect(analyser);
    const levels = new Uint8Array(analyser.frequencyBinCount);
    const bars = [...$("meter").children];
    ears = context;
    const look = () => {
      if (ears !== context) return;
      analyser.getByteFrequencyData(levels);
      // Speech is in the lower part, so the bars show the first bands.
      bars.forEach((bar, band) => bar.style.setProperty("--loud", levels[band + 1] / 255));
      requestAnimationFrame(look);
    };
    look();
  } catch {
    // The meter stays still. The call is checked as usual.
  }
}

// A locked screen can switch the microphone off. Some browsers do not support this.
async function keepScreenOn() {
  wakeLock = (await navigator.wakeLock?.request("screen").catch(() => null)) ?? null;
  if (!stream) wakeLock?.release();
}

async function start() {
  if (needsCode) {
    try {
      await api("/api/code");
    } catch (problem) {
      error = explain(problem);
      return;
    }
  }
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch {
    error = { key: "micBlocked" };
    return;
  }
  // Runs if the microphone is unplugged or its permission is taken away, not when we stop it.
  stream.getAudioTracks()[0].onended = () => {
    stop();
    error = { key: "micLost" };
    render();
  };
  session += 1;
  callId = randomId(16);
  guardianSays = null;
  invitation = null;
  setRisk(null);
  transcript = "";
  quietClips = 0;
  error = null;
  warned = false;
  prepareWarning();
  recordClip();
  listenToLoudness();
  watchGuardians(session);
  keepScreenOn();
}

function stop({ keepVoice = false } = {}) {
  session += 1;
  const tracks = stream.getTracks();
  stream = null;
  if (recorder.state === "recording") recorder.stop();
  tracks.forEach((track) => track.stop());
  ears?.close();
  ears = null;
  if (!keepVoice) player?.pause();
  wakeLock?.release();
  error = null;
  if (risk?.level === "low") setRisk(null); // a warning stays on screen after the call
  question = null;
  if (guardianSays) api(`/api/calls/${callId}/end`, { method: "POST" }).catch(() => {}); // wipes the script
  if (guardianSays?.answer !== "scam") guardianSays = null;
  refreshGuardians();
}

// A made-up call with saved answers and a saved voice, so it needs no code and uses no credits.
async function startPractice() {
  session += 1;
  const mine = session;
  practising = true;
  guardianSays = null;
  setRisk(null);
  transcript = "";
  error = null;
  // Phones only allow sound that starts with a tap, so start it silently now.
  player = new Audio(`/practice/${language}.mp3`);
  player.muted = true;
  player.play().catch(() => {});
  render();
  try {
    for (const step of await api("/practice/call.json")) {
      await new Promise((done) => setTimeout(done, PRACTICE_STEP_MS));
      if (mine !== session) return;
      const turnedRed = step.risk.level === "high" && risk?.level !== "high";
      transcript = step.transcript;
      setRisk(step.risk);
      render();
      if (turnedRed) {
        player.src = `/practice/${language}.mp3`; // the language may have changed
        player.muted = false;
        player.play().catch(() => {});
      }
    }
  } catch (problem) {
    if (mine !== session) return;
    endPractice();
    error = explain(problem);
    render();
  }
}

function endPractice() {
  session += 1;
  practising = false;
  setRisk(null);
  transcript = "";
  player.pause();
}

$("practice").addEventListener("click", () => {
  if (practising) endPractice();
  else startPractice();
  render();
  window.scrollTo(0, 0);
});

$("code-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  // People may type spaces or a long dash between the parts.
  code = $("code").value.toUpperCase().replace(/[^A-Z0-9]+/g, "-").replace(/^-|-$/g, "");
  error = null;
  try {
    await api("/api/code");
  } catch (problem) {
    error = explain(problem);
  }
  if (code) localStorage.setItem("code", code);
  refreshGuardians();
});

$("guardian-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    invitation = await postJson("/api/guardians/invite", { name: $("ward").value.trim() });
    drawQr(invitation.qr);
    copied = false;
    error = null;
    waitForGuardian();
  } catch (problem) {
    error = explain(problem);
  }
  render();
});

$("guardian-copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(invitation.link);
    copied = true;
  } catch {
    prompt("", invitation.link); // the browser blocks copying, so let them copy it by hand
  }
  render();
});

$("change-code").addEventListener("click", () => {
  forgetCode();
  error = null;
  render();
  $("code").value = "";
  $("code").focus();
});

$("toggle").addEventListener("click", async () => {
  $("toggle").disabled = true;
  if (stream) stop();
  else await start();
  render();
  window.scrollTo(0, 0);
});

$("script-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = $("script").value;
  try {
    const result = await postJson("/api/analyze-text", { text });
    setRisk(null); // this is another call
    setRisk(result.risk);
    guardianSays = null;
    transcript = text;
    error = null;
  } catch (problem) {
    error = explain(problem);
  }
  render();
  window.scrollTo(0, 0);
});

document.addEventListener("visibilitychange", () => {
  if (document.hidden) return;
  if (stream) keepScreenOn();
  else if (guardians) refreshGuardians();
});

async function load() {
  const [shared, words, health, names] = await Promise.all([
    readJson("/site.json"),
    readJson("/strings.json"),
    api("/api/health"),
    readJson("/scams.json").catch(() => ({})), // without it, scams have their English names
  ]);
  site = shared;
  strings = words;
  scams = names;
  needsCode = health.needs_code;
  showOpenCode(health.open_code);
  guardians = health.guardians ? [] : null;
  render();

  const notes = {
    mock: "Practice mode: answers are fake and no credits are used.",
    missing_key: "No API key found. Add SARVAM_API_KEY to .env, or set MOCK_SARVAM=true.",
  };
  $("mode").textContent = notes[health.mode] ?? "";
  $("mode").hidden = !notes[health.mode];
  refreshGuardians();
}

$("meter").replaceChildren(...Array.from({ length: METER_BARS }, () => document.createElement("i")));
load().catch((problem) => ($("error").textContent = problem.message));
