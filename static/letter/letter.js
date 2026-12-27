import { $, browserCode, newsSource, setList, setText } from "/site.js";
import { api, callWords, drawTool, isLocked, isRefused, language, postJson, reason, say, scams, sentences, startTool } from "/tool.js";

const LEVELS = ["low", "medium", "high"];

// What the page shows. Change these values, then call render().
let reading = false;
let result = null; // the server's answer, with the language that its summary is in
let failed = null; // { key, why }: key is one of this page's sentences, why() gives the cause
let file = null;
let example = null; // the saved example, while it is on the screen

const player = new Audio();
let voices = {}; // the spoken warning in each language, as an address. null in practice mode, which has no sound

function render() {
  const answer = example ? { ...example, summary: example.summary[language], language } : result;
  const view = reading ? "reading" : failed ? "problem" : (answer?.risk.level ?? "idle");
  document.body.dataset.view = view;
  document.body.toggleAttribute("data-busy", reading);
  drawTool({ hasExample: Boolean(example), canOpen: !file });
  const risk = answer?.risk;

  const problem = failed && sentences(say(failed.key));
  setText($("headline"), view === "idle" ? say("title") : problem ? problem[0] : say(view));
  $("about").hidden = view !== "idle";
  $("alert").toggleAttribute("hidden", view !== "problem");
  // A letter with no signs can still be a scam, and a problem says nothing about the letter. So both give advice.
  setList($("advice"), problem ? problem.slice(1) : risk ? sentences(say(`${view}Advice`)) : []);
  setText($("cause"), failed ? failed.why() : "");
  $("office").hidden = view !== "medium" && view !== "high";
  $("progress").hidden = !reading;
  renderMatch(risk?.match);

  $("choose").disabled = reading;
  $("choose").hidden = isLocked();
  $("choose").classList.toggle("second", Boolean(answer));
  $("hear").hidden = view !== "high" || (!example && voices[language] === null);

  // Without a summary, show nothing: the letter itself has the scammer's phone number in it.
  $("says").hidden = !answer?.summary;
  setText($("summary"), answer?.summary ?? "");
  $("summary").lang = answer?.summary ? browserCode(answer.language) : "";
  // A real tax letter is also "from an authority". Under "No warning signs found", that would only confuse.
  $("why").hidden = !risk?.reasons.length || view === "low";
  setList($("reasons"), (risk?.reasons ?? []).map((sign) => callWords("reasons")[sign] ?? sign));
  $("sent").hidden = !file && !example;
}

function renderMatch(match) {
  $("match").hidden = !match;
  if (!match) return;
  setText($("match-name"), scams.names[match.id]?.[language] ?? match.name);
  $("match-source").hidden = !match.url;
  if (!match.url) return;
  const link = $("match-source").querySelector("a");
  setText(link, newsSource(match, language));
  link.href = match.url;
}

function showFile(chosen) {
  file = chosen;
  URL.revokeObjectURL($("photo").src);
  const isPicture = file.type.startsWith("image/");
  $("photo").hidden = !isPicture;
  if (isPicture) $("photo").src = URL.createObjectURL(file);
  else $("photo").removeAttribute("src");
  setText($("file-name"), isPicture ? "" : file.name);
}

async function check(chosen) {
  player.pause();
  result = failed = example = null; // an old result must never stay next to a new letter
  reading = true;
  showFile(chosen);
  render();
  window.scrollTo(0, 0);
  try {
    const form = new FormData();
    form.append("file", chosen);
    form.append("language", language);
    const asked = language; // it may change while we wait
    const answer = await api("/api/letter", { method: "POST", body: form });
    if (!LEVELS.includes(answer.risk?.level)) throw new Error("The server could not answer.");
    result = { ...answer, language: asked };
  } catch (problem) {
    if (isRefused(problem)) file = null;
    // 422 means that the letter could not be read. The server says why in English, but our sentence is enough.
    else if (problem.status === 422) failed = { key: "unreadable", why: () => "" };
    else failed = { key: "problem", why: reason(problem) };
  }
  reading = false;
  render();
  if (result?.risk.level === "high") speakWarning();
}

/** Speaks the warning. If the phone does not allow it, the person can still press the button. */
async function speakWarning() {
  const wanted = language;
  try {
    if (!(wanted in voices)) {
      const { audio } = await postJson("/api/letter/warning", { language: wanted });
      voices[wanted] = audio && `data:audio/wav;base64,${audio}`;
    }
    if (!voices[wanted]) return render();
    if (result?.risk.level !== "high") return;
    player.muted = false;
    player.src = voices[wanted];
    await player.play();
  } catch {
    // The red screen says the same, and the button tries again.
  }
}

// A made-up letter with Sarvam's saved answers and a saved voice, so it needs no code and uses no credits.
async function openExample() {
  $("example").disabled = true;
  hearExample(); // before the answers arrive, because phones only allow sound right after the tap
  failed = null;
  try {
    const saved = await api("/examples/letter.json");
    if (file) return; // meanwhile they chose a letter of their own
    example = saved;
    $("photo").src = "/examples/letter.jpg";
    $("photo").hidden = false;
    setText($("file-name"), "");
  } catch (problem) {
    if (file) return;
    player.pause();
    failed = { key: "problem", why: reason(problem) };
  }
  render();
  window.scrollTo(0, 0);
}

function closeExample() {
  player.pause();
  example = null;
  render();
  window.scrollTo(0, 0);
}

function hearExample() {
  player.muted = false;
  player.src = `/examples/${language}.mp3`;
  player.play().catch(() => {}); // the red screen says the same
}

$("example").addEventListener("click", () => (example ? closeExample() : openExample()));
$("choose").addEventListener("click", () => {
  // Phones only allow sound that starts with a tap, so start it silently now.
  player.src = `/practice/${language}.mp3`;
  player.muted = true;
  player.play().catch(() => {});
  $("file").value = ""; // so the same file can be chosen again
  $("file").click();
});
$("file").addEventListener("change", () => $("file").files[0] && check($("file").files[0]));
$("hear").addEventListener("click", () => (example ? hearExample() : speakWarning()));

startTool("letter", render);
