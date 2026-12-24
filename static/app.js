const CLIP_MS = 8000; // Sarvam accepts clips of up to 30 seconds
const HEADLINES = { low: "No strong warning signs", medium: "Be careful", high: "This sounds like a scam" };

const $ = (id) => document.getElementById(id);
let stream = null;
let recorder = null;
let transcript = "";
let warned = false;
let session = 0; // increases on every start, so late replies from an old call are ignored
let queue = Promise.resolve(); // clips are analysed one at a time, in order

async function api(path, options) {
  const response = await fetch(path, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof body.detail === "string" ? body.detail : "Something went wrong. Please try again.");
  }
  return body;
}

const postJson = (path, data) =>
  api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });

function showRisk({ score, level, reasons }) {
  const percent = Math.round(score * 100);
  $("panel").dataset.level = level;
  $("headline").textContent = HEADLINES[level];
  $("score").textContent = `Risk ${percent}%`;
  $("bar").style.width = `${percent}%`;
  $("reasons").replaceChildren(
    ...reasons.map((reason) => Object.assign(document.createElement("li"), { textContent: reason })),
  );
}

async function speakWarning() {
  const { audio } = await postJson("/api/warning", { language: $("language").value });
  if (!audio) return; // mock mode has no sound
  const player = new Audio(`data:audio/wav;base64,${audio}`);
  const mute = (muted) => stream?.getAudioTracks().forEach((track) => (track.enabled = !muted));
  player.onended = () => mute(false);
  mute(true); // do not analyse our own warning
  await player.play().catch((error) => {
    mute(false);
    throw error;
  });
}

async function analyseClip(blob, clipSession) {
  if (clipSession !== session) return;
  const form = new FormData();
  form.append("file", blob, "clip");
  form.append("history", transcript);
  const result = await api("/api/analyze", { method: "POST", body: form });
  if (clipSession !== session) return;
  transcript = result.transcript;
  $("transcript").textContent = transcript || "Nothing yet.";
  $("error").textContent = "";
  showRisk(result.risk);
  if (result.risk.level === "high" && !warned) {
    warned = true;
    await speakWarning();
  }
}

// Each clip is a complete recording, so the server can read it on its own.
function recordClip() {
  const clipSession = session;
  const current = new MediaRecorder(stream);
  recorder = current;
  current.ondataavailable = ({ data }) => {
    if (!data.size) return;
    queue = queue
      .then(() => analyseClip(data, clipSession))
      .catch((error) => ($("error").textContent = error.message));
  };
  current.onstop = () => {
    if (stream && clipSession === session) recordClip();
  };
  current.start();
  setTimeout(() => current.state === "recording" && current.stop(), CLIP_MS);
}

async function start() {
  $("error").textContent = "";
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch {
    $("error").textContent = "Please allow the microphone, then try again.";
    return;
  }
  session += 1;
  transcript = "";
  warned = false;
  $("transcript").textContent = "Nothing yet.";
  showRisk({ score: 0, level: "low", reasons: [] });
  $("headline").textContent = "Listening…";
  $("toggle").textContent = "Stop listening";
  recordClip();
}

function stop() {
  const tracks = stream.getTracks();
  stream = null; // tells onstop not to start another clip
  if (recorder.state === "recording") recorder.stop();
  tracks.forEach((track) => track.stop());
  $("toggle").textContent = "Start listening";
}

$("toggle").addEventListener("click", async () => {
  $("toggle").disabled = true;
  if (stream) stop();
  else await start();
  $("toggle").disabled = false;
});

$("script-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("error").textContent = "";
  try {
    showRisk((await postJson("/api/analyze-text", { text: $("script").value })).risk);
  } catch (error) {
    $("error").textContent = error.message;
  }
});

api("/api/health")
  .then(({ mode }) => {
    const notes = {
      mock: "Practice mode: answers are fake and no credits are used.",
      missing_key: "No API key found. Add SARVAM_API_KEY to .env, or set MOCK_SARVAM=true.",
    };
    $("mode").textContent = notes[mode] ?? "";
    $("mode").hidden = !notes[mode];
  })
  .catch(() => ($("error").textContent = "Cannot reach the server."));
