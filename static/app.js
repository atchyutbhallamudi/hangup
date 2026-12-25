const CLIP_MS = 8000; // Sarvam accepts clips of up to 30 seconds
const QUIET_CLIPS = 2; // this many clips in a row without words means we cannot hear the call
const PRACTICE_STEP_MS = 3000; // how long each line of the practice call stays on screen

const $ = (id) => document.getElementById(id);
let strings = {}; // page wording for each language, from strings.json
let language = "en-IN";

// What the page shows. Change these values, then call render().
let risk = null;
let transcript = "";
let quietClips = 0;
let error = null; // { key, detail }: key is a sentence in strings.json, detail is technical English
let practising = false; // the practice call is on screen
let needsCode = false; // this server only checks calls for people with an access code
let code = localStorage.getItem("code") ?? "";

let stream = null;
let recorder = null;
let player = null;
let wakeLock = null;
let warned = false;
let session = 0; // changes on every start and stop, so late replies are ignored
let queue = Promise.resolve(); // clips are analysed one at a time, in order

async function api(path, options = {}) {
  const headers = { ...options.headers, "X-Access-Code": code };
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
  return stream || practising ? "listening" : "idle";
}

function render() {
  const words = strings[language];
  const view = currentView();
  const percent = Math.round((risk?.score ?? 0) * 100);
  const reasons = risk?.reasons ?? [];
  const locked = needsCode && !code;
  const cannotHear = stream && quietClips >= QUIET_CLIPS && view !== "high";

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

  const lastLine = transcript && `\n“${transcript.split("\n").at(-1)}”`; // so visitors can follow the practice call
  setText($("hint"), practising ? words.practiceNote + lastLine : cannotHear ? words.cannotHear : "");
  setText($("error"), error ? [words[error.key], error.detail].filter(Boolean).join(" ") : "");
  setText($("toggle"), stream ? words.stop : words.start);
  $("toggle").disabled = false;
  $("toggle").hidden = locked || practising;
  $("code-form").hidden = !locked || practising;
  $("change-code").hidden = !needsCode || locked || practising || Boolean(stream);
  setText($("practice"), practising ? words.practiceEnd : words.practice);
  $("practice").hidden = Boolean(stream);
  $("practice").classList.toggle("second", !locked || practising); // the main button for a visitor without a code
  $("tester").hidden = locked || practising;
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
  risk = null;
  transcript = "";
  quietClips = 0;
  error = null;
  warned = false;
  recordClip();
  keepScreenOn();
}

function stop({ keepVoice = false } = {}) {
  session += 1;
  const tracks = stream.getTracks();
  stream = null;
  if (recorder.state === "recording") recorder.stop();
  tracks.forEach((track) => track.stop());
  if (!keepVoice) player?.pause();
  wakeLock?.release();
  error = null;
  if (risk?.level === "low") risk = null; // a warning stays on screen after the call
}

// A made-up call with saved answers and a saved voice, so it needs no code and uses no credits.
async function startPractice() {
  session += 1;
  const mine = session;
  practising = true;
  risk = null;
  transcript = "";
  error = null;
  // Phones only allow sound that starts with a tap, so start it silently now.
  player = new Audio(`practice/${language}.mp3`);
  player.muted = true;
  player.play().catch(() => {});
  render();
  try {
    for (const step of await api("practice/call.json")) {
      await new Promise((done) => setTimeout(done, PRACTICE_STEP_MS));
      if (mine !== session) return;
      const turnedRed = step.risk.level === "high" && risk?.level !== "high";
      ({ transcript, risk } = step);
      render();
      if (turnedRed) {
        player.src = `practice/${language}.mp3`; // the language may have changed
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
  risk = null;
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
    ({ risk } = await postJson("/api/analyze-text", { text }));
    transcript = text;
    error = null;
  } catch (problem) {
    error = explain(problem);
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
  const [words, health] = await Promise.all([api("strings.json"), api("/api/health")]);
  strings = words;
  needsCode = health.needs_code;
  const browser = navigator.languages.map((code) => `${code.slice(0, 2)}-IN`.replace("or-", "od-"));
  const wanted = [localStorage.getItem("language"), ...browser];
  chooseLanguage(wanted.find((code) => code in strings) ?? "en-IN");

  const notes = {
    mock: "Practice mode: answers are fake and no credits are used.",
    missing_key: "No API key found. Add SARVAM_API_KEY to .env, or set MOCK_SARVAM=true.",
  };
  $("mode").textContent = notes[health.mode] ?? "";
  $("mode").hidden = !notes[health.mode];
}

load().catch((problem) => ($("error").textContent = problem.message));
