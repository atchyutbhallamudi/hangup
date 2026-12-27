import { $, LANGUAGES, browserCode, setList, setText } from "/site.js";
import { api, callWords, checkCode, drawTool, isLocked, isRefused, language, postJson, reason, say, sentences, startTool } from "/tool.js";

// Sarvam's Dictate takes 30 seconds at most, so a long story is sent in clips. A clip ends when the person takes a
// breath, so no word or number is cut in two. If there is no pause, it ends anyway.
const CLIP_MS = 12_000;
const LONGEST_CLIP_MS = 28_000;
const PAUSE_MS = 600;
// In a clip without speech, Dictate can hear words that nobody said. They must not get into a complaint.
const LEAST_SPEECH_MS = 300;
const CLEAR_SPEECH_MS = 3000; // if there was this much and Dictate heard nothing, the story has a hole
const SILENCE = 0.004; // quieter than this is not speech, on a scale from 0 to 1
const LOOK_MS = 100;
const STORY_MS = 5 * 60_000; // in case somebody forgets to press Stop
const RETRY_MS = 1000;
const METER_BARS = 24;

// The colour of the screen for each answer to "What was lost?"
const VIEWS = { money: "high", details: "high", unclear: "medium", nothing: "low" };
const MISSING = {
  when: "missingWhen",
  amount_lost: "missingAmount",
  bank: "missingBank",
  transaction_id: "missingTransaction",
  caller_number: "missingCaller",
};

// What the page shows. Change these values, then call render().
let waiting = ""; // "yourWords" while the server writes down a clip, "writing" while it drafts the complaint
let complaint = null; // the server's answer, with the language of its translation
let failed = null; // { text, why }: both give a sentence in the language of the menu
let hasHole = false; // a clip with speech came back without words
let canType = false; // without a microphone, the person can still write the story
let copied = false;

let stream = null;
let recorder = null;
let ears = null; // measures how loud it is, for the meter and to find a pause
let clip = null; // the clip that is being recorded: { spoken }, for how many milliseconds somebody spoke
let ticker = null;
let wakeLock = null;
let session = 0; // changes on every start, so late replies are ignored
let queue = Promise.resolve(); // clips are written down one at a time, in order

const story = $("story");
const setFailed = (key, why = () => "") => (failed = { text: () => say(key), why });

function currentView() {
  if (stream) return "listening";
  if (waiting) return "reading";
  return failed ? "problem" : complaint ? VIEWS[complaint.lost] : "idle";
}

function render() {
  const view = currentView();
  const told = Boolean(story.value.trim());
  document.body.dataset.view = view;
  document.body.toggleAttribute("data-busy", Boolean(stream || waiting));
  document.body.toggleAttribute("data-live", Boolean(stream)); // no button sounds while the microphone is on
  document.querySelectorAll(".home").forEach((link) => (link.inert = Boolean(stream)));
  drawTool();

  const lines = view === "problem" ? sentences(failed.text()) : complaint && !waiting && !stream ? sentences(say(complaint.lost)) : [];
  setText($("headline"), lines[0] ?? say(waiting && !stream ? waiting : "title"));
  setList($("advice"), lines.slice(1));
  setText($("cause"), view === "problem" ? failed.why() : "");
  $("alert").toggleAttribute("hidden", view !== "problem");
  $("about").hidden = view !== "idle" || told;
  $("hearing").hidden = !stream;
  $("progress").hidden = view !== "reading";

  // If the big sentence already says to call 1930, only the number is under it.
  $("urgent").hidden = Boolean(stream) || view === "low";
  setText($("if-lost"), lines.some((line) => line.includes("1930")) ? "" : sentences(say("unclear"))[0]);

  const locked = isLocked();
  $("told").hidden = !(told || canType) || locked;
  $("write").disabled = Boolean(stream || waiting);
  $("write").classList.toggle("second", Boolean(complaint));
  // Before there is a complaint, the story is the next thing to look at. Afterwards the complaint is.
  const place = complaint ? document.querySelector(".papers") : document.querySelector(".now");
  if ($("told").parentElement !== place) place.insertBefore($("told"), complaint ? null : $("privacy"));

  $("record").hidden = locked;
  $("record").disabled = Boolean(waiting) && !stream;
  $("record").classList.toggle("second", !stream && told);
  setText($("record-word"), say(stream ? "stop" : told ? "more" : "record"));

  $("lacking").hidden = !complaint?.missing.length;
  setList($("missing"), (complaint?.missing ?? []).map((name) => say(MISSING[name])));
  $("draft").hidden = !complaint;
  setText($("copied"), copied ? sentences(callWords("guardianCopied"))[0] : "");
  $("own").hidden = !complaint?.translation;
  setText($("own-language"), complaint ? LANGUAGES[complaint.language][0] : "");
  setText($("translation"), complaint?.translation ?? "");
  $("own").lang = complaint ? browserCode(complaint.language) : "";
}

/** Sends one clip. If the connection fails, it tries once more, because the person's words would be lost. */
async function writeDown(sound) {
  const send = () => {
    const form = new FormData();
    form.append("file", sound, "clip");
    return api("/api/story/listen", { method: "POST", body: form });
  };
  try {
    return (await send()).text;
  } catch (problem) {
    if ([401, 422, 429].includes(problem.status)) throw problem;
    await new Promise((done) => setTimeout(done, RETRY_MS));
    return (await send()).text;
  }
}

async function hear(sound, clipSession, spoken) {
  if (clipSession !== session) return;
  try {
    const text = await writeDown(sound);
    if (clipSession !== session) return;
    if (typeof text !== "string") throw new Error("The server could not answer.");
    story.value = `${story.value.trim()} ${text}`.trim().slice(0, story.maxLength);
    if (story.value.length >= story.maxLength) stop();
  } catch (problem) {
    if (clipSession !== session) return;
    if (problem.status === 422) {
      hasHole ||= spoken >= CLEAR_SPEECH_MS; // otherwise it was only a long pause
      return;
    }
    session += 1; // the later clips would leave a hole in the story
    stop();
    waiting = "";
    if (isRefused(problem)) failed = null;
    else setFailed(problem.status === 429 ? "problem" : "notHeard", reason(problem));
  }
  render();
}

// Each clip is a complete recording, so the server can read it on its own.
function recordClip() {
  const clipSession = session;
  const mine = (clip = { spoken: 0 });
  recorder = new MediaRecorder(stream);
  recorder.ondataavailable = ({ data }) => {
    if (data.size && mine.spoken >= LEAST_SPEECH_MS) queue = queue.then(() => hear(data, clipSession, mine.spoken));
  };
  recorder.start();
}

/** Moves the meter and the clock, and starts the next clip at a pause. */
function listen() {
  const began = Date.now();
  let clipBegan = began;
  let lastLoud = began;
  let loudest = 0;
  const analyser = new AnalyserNode(ears, { fftSize: 1024, smoothingTimeConstant: 0.5 });
  new MediaStreamAudioSourceNode(ears, { mediaStream: stream }).connect(analyser);
  const levels = new Uint8Array(analyser.frequencyBinCount);
  const wave = new Float32Array(analyser.fftSize);
  const bars = [...$("meter").children];
  ticker = setInterval(() => {
    const now = Date.now();
    analyser.getByteFrequencyData(levels);
    bars.forEach((bar, band) => bar.style.setProperty("--loud", levels[2 + band * 3] / 255));
    setText($("clock"), new Date(now - began).toISOString().slice(15, 19)); // 0:07
    analyser.getFloatTimeDomainData(wave);
    const volume = Math.sqrt(wave.reduce((sum, value) => sum + value * value, 0) / wave.length);
    loudest = Math.max(volume, loudest * 0.995);
    // If this browser does not measure the sound, every moment counts as speech.
    const isHeard = ears.state !== "running" || volume > SILENCE;
    // Soft speech after a loud noise still counts. An invented word can be deleted, but a lost one is gone.
    if (isHeard) clip.spoken += LOOK_MS;
    if (isHeard && volume >= loudest * 0.2) lastLoud = now;
    const age = now - clipBegan;
    if (now - began > STORY_MS) return stopAndShow();
    if (age > LONGEST_CLIP_MS || (age > CLIP_MS && now - lastLoud > PAUSE_MS)) {
      const old = recorder;
      recordClip(); // first the new one, so nothing is missed in between
      old.stop();
      clipBegan = now;
    }
  }, LOOK_MS);
}

async function start() {
  try {
    await checkCode();
  } catch (problem) {
    if (!isRefused(problem)) setFailed("problem", reason(problem));
    return;
  }
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch {
    failed = { text: () => callWords("micBlocked"), why: () => "" };
    canType = true;
    return;
  }
  stream.getAudioTracks()[0].onended = stopAndShow; // the microphone was unplugged, or its permission taken away
  session += 1;
  failed = complaint = null;
  hasHole = false;
  ears = new AudioContext();
  recordClip();
  listen();
  // A locked screen can switch the microphone off. Some browsers do not support this.
  wakeLock = (await navigator.wakeLock?.request("screen").catch(() => null)) ?? null;
  if (!stream) wakeLock?.release();
}

function stop() {
  if (!stream) return;
  clearInterval(ticker);
  const tracks = stream.getTracks();
  stream = null;
  if (recorder.state === "recording") recorder.stop(); // this still sends the last clip
  tracks.forEach((track) => track.stop());
  ears.close();
  wakeLock?.release();
}

/** Stops, waits until the last words are on the page, and shows them. */
async function stopAndShow() {
  if (!stream) return;
  const mine = session;
  // If the microphone was unplugged, the recorder has already stopped by itself.
  const sent = new Promise((done) =>
    recorder.state === "recording" ? recorder.addEventListener("stop", done) : setTimeout(done, 300),
  );
  stop();
  waiting = "yourWords";
  render();
  await sent;
  await queue;
  if (mine !== session) return;
  waiting = "";
  if (!story.value.trim() || hasHole) setFailed("notHeard");
  render();
  if (story.value.trim()) $("told").scrollIntoView({ block: "center" });
}

$("record").addEventListener("click", async () => {
  if (stream) return stopAndShow();
  $("record").disabled = true;
  await start();
  render();
  window.scrollTo(0, 0);
});

$("told").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!story.value.trim()) return;
  waiting = "writing";
  failed = complaint = null; // the first step for an old story must not stay on the screen
  copied = false;
  render();
  window.scrollTo(0, 0);
  try {
    const asked = language; // it may change while we wait
    const answer = await postJson("/api/story/complaint", { text: story.value.trim(), language: asked });
    if (!(answer.lost in VIEWS) || !answer.complaint) throw new Error("The server could not answer.");
    complaint = { ...answer, language: asked };
    $("complaint").value = answer.complaint;
  } catch (problem) {
    if (problem.status === 422) setFailed("notAStory");
    else if (!isRefused(problem)) setFailed("problem", reason(problem));
  }
  waiting = "";
  render();
});

$("copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("complaint").value);
    copied = true;
  } catch {
    $("complaint").select(); // the browser blocks copying, so let them copy it by hand
  }
  render();
});
$("complaint").addEventListener("input", () => {
  copied = false;
  render();
});

$("meter").replaceChildren(...Array.from({ length: METER_BARS }, () => document.createElement("i")));
startTool("story", render);
