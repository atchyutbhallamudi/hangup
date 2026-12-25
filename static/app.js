const CLIP_MS = 8000; // Sarvam accepts clips of up to 30 seconds
const QUIET_CLIPS = 2; // this many clips in a row without words means we cannot hear the call

const $ = (id) => document.getElementById(id);
let strings = {}; // page wording for each language, from strings.json
let language = "en-IN";

// What the page shows. Change these values, then call render().
let risk = null;
let transcript = "";
let quietClips = 0;
let error = null; // { key, detail }: key is a sentence in strings.json, detail is technical English

let stream = null;
let recorder = null;
let player = null;
let wakeLock = null;
let warned = false;
let session = 0; // changes on every start and stop, so late replies are ignored
let queue = Promise.resolve(); // clips are analysed one at a time, in order

async function api(path, options) {
  const response = await fetch(path, options).catch(() => {
    throw new Error("Cannot reach the server.");
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof body.detail === "string" ? body.detail : "The server could not answer.");
  }
  return body;
}

const postJson = (path, data) =>
  api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });

// Only touch the page when something changed, so screen readers do not repeat themselves.
function setText(element, text) {
  if (element.textContent !== text) element.textContent = text;
}

function setList(id, items) {
  const list = $(id);
  if (JSON.stringify([...list.children].map((item) => item.textContent)) === JSON.stringify(items)) return;
  list.replaceChildren(...items.map((text) => Object.assign(document.createElement("li"), { textContent: text })));
}

function currentView() {
  if (risk && (transcript || risk.level !== "low")) return risk.level;
  return stream ? "listening" : "idle";
}

function render() {
  const words = strings[language];
  const view = currentView();
  const percent = Math.round((risk?.score ?? 0) * 100);
  const reasons = risk?.reasons ?? [];

  document.documentElement.lang = language.replace("od-", "or-"); // Sarvam says od for Odia, browsers say or
  if (document.body.dataset.view !== view) {
    document.body.dataset.view = view;
    showChosenLanguage();
  }
  document.querySelectorAll("[data-text]").forEach((element) => setText(element, words[element.dataset.text]));

  $("status").hidden = !stream;
  setText($("headline"), words[view]);
  setList("steps", view === "idle" ? words.steps : []);
  setList("advice", words[`${view}Advice`] ?? []);
  $("risk").hidden = view === "idle" || view === "listening";
  $("bar").style.width = `${percent}%`;
  setText($("score"), `${words.risk} ${percent}%`);
  $("why").hidden = !reasons.length;
  setList("reasons", reasons.map((reason) => words.reasons[reason] ?? reason));

  setText($("hint"), stream && quietClips >= QUIET_CLIPS && view !== "high" ? words.cannotHear : "");
  setText($("error"), error ? [words[error.key], error.detail].filter(Boolean).join(" ") : "");
  setText($("toggle"), stream ? words.stop : words.start);
  $("toggle").disabled = false;
  $("check").disabled = Boolean(stream);

  if ($("transcript").textContent !== (transcript || words.transcriptEmpty)) {
    $("transcript").textContent = transcript || words.transcriptEmpty;
    $("transcript").scrollTop = $("transcript").scrollHeight;
  }
}

async function speakWarning(clipSession) {
  const mute = (muted) => stream?.getAudioTracks().forEach((track) => (track.enabled = !muted));
  try {
    const { audio } = await postJson("/api/warning", { language }); // if this fails, the next clip tries again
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
  }
}

async function analyseClip(blob, clipSession) {
  if (clipSession !== session) return;
  try {
    const form = new FormData();
    form.append("file", blob, "clip");
    form.append("history", transcript);
    const result = await api("/api/analyze", { method: "POST", body: form });
    if (clipSession !== session) return;
    transcript = result.transcript;
    quietClips = result.text ? 0 : quietClips + 1;
    error = null;
    // Once a call looks like a scam, keep the warning up until the next call.
    if (risk?.level !== "high" || result.risk.level === "high") risk = result.risk;
    render(); // show the warning before trying to play it
    if (risk.level === "high" && !warned) await speakWarning(clipSession);
  } catch (problem) {
    if (clipSession === session) error = { key: "problem", detail: problem.message };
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

// A locked screen can switch the microphone off. Some browsers do not support this.
async function keepScreenOn() {
  wakeLock = (await navigator.wakeLock?.request("screen").catch(() => null)) ?? null;
  if (!stream) wakeLock?.release();
}

async function start() {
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
  risk = null;
  transcript = "";
  quietClips = 0;
  error = null;
  warned = false;
  recordClip();
  keepScreenOn();
}

function stop() {
  session += 1;
  const tracks = stream.getTracks();
  stream = null;
  if (recorder.state === "recording") recorder.stop();
  tracks.forEach((track) => track.stop());
  player?.pause();
  wakeLock?.release();
  error = null;
  if (risk?.level === "low") risk = null; // a warning stays on screen after the call
}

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
    ({ risk } = await postJson("/api/analyze-text", { text }));
    transcript = text;
    error = null;
  } catch (problem) {
    error = { key: "problem", detail: problem.message };
  }
  render();
  window.scrollTo(0, 0);
});

document.addEventListener("visibilitychange", () => {
  if (stream && document.visibilityState === "visible") keepScreenOn();
});

// During a call the languages are one row that scrolls, so bring the chosen one into sight.
function showChosenLanguage() {
  const row = $("languages");
  row.scrollLeft = row.querySelector(":checked").parentElement.offsetLeft - row.offsetLeft;
}

function chooseLanguage(choice) {
  language = choice;
  document.querySelector(`input[value="${choice}"]`).checked = true;
  render();
  showChosenLanguage();
}

$("languages").addEventListener("change", ({ target }) => {
  localStorage.setItem("language", target.value);
  chooseLanguage(target.value);
});

async function load() {
  strings = await api("strings.json");
  const browser = navigator.languages.map((code) => `${code.slice(0, 2)}-IN`.replace("or-", "od-"));
  const wanted = [localStorage.getItem("language"), ...browser];
  chooseLanguage(wanted.find((code) => code in strings) ?? "en-IN");

  const { mode } = await api("/api/health");
  const notes = {
    mock: "Practice mode: answers are fake and no credits are used.",
    missing_key: "No API key found. Add SARVAM_API_KEY to .env, or set MOCK_SARVAM=true.",
  };
  $("mode").textContent = notes[mode] ?? "";
  $("mode").hidden = !notes[mode];
}

load().catch((problem) => ($("error").textContent = problem.message));
