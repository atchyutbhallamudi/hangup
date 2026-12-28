// Plays a saved run of a made-up call. "python -m app.recording" makes it.
import { $, loadType, readJson, setText } from "/site.js";

const MODELS = { saaras: "Saaras v4", prism: "Prism", "sarvam-105b": "Sarvam 105B" };
const LEVELS = { listening: "Listening", low: "No signs yet", medium: "Be careful", high: "Hang up" };
const COLOURS = { low: "Blue", medium: "Yellow", high: "Red" };
const SIGNS = {
  authority: "Claims to be from an authority",
  threat: "Threatens arrest, legal action or blocking",
  secrecy: "Demands secrecy, or says not to hang up",
  payment: "Asks for money",
  credentials: "Asks for an OTP, PIN or password",
  trick: "Seems to be tricking the listener",
};
const LIVE_STEPS = { saaras: "speech", prism: "decision", "sarvam-105b": "second" };
const AFTER = 2; // seconds to show after the last word, while the last clip is checked

const recording = await readJson("run.json");
const length = recording.seconds + AFTER;
const sound = new Audio("call.wav");
sound.preload = "none";

// What the page shows. Change these values, then call render().
let run = "usual";
let chosen = recording.runs.usual.length - 1;
let now = Infinity; // seconds since the call began. Infinity shows the whole run.
let shown = ""; // the clip whose details are on the page, so that they are not drawn again for every frame
let ended = 0; // when the sound stopped, because the last clip is checked after that

const steps = () => recording.runs[run];
const ready = (step) => step.at + step.ms / 1000; // when the phone gets the answer
const share = (seconds) => `${(100 * seconds) / length}%`;
const inSeconds = (ms) => `${(ms / 1000).toFixed(2)} s`;

function make(tag, className, text = "") {
  return Object.assign(document.createElement(tag), { className, textContent: text });
}

function place(element, start, end) {
  element.style.left = share(start);
  element.style.width = share(end - start);
  element.dataset.from = start; // hidden until the call gets there
  return element;
}

function drawSound() {
  const bars = recording.loudness;
  const step = recording.seconds / bars.length;
  $("sound").setAttribute("viewBox", `0 0 ${length} 100`);
  $("sound").firstElementChild.setAttribute(
    "d",
    bars.map((loud, i) => `M${(i + 0.5) * step} ${50 - Math.max(loud, 3) / 2.2}V${50 + Math.max(loud, 3) / 2.2}`).join(""),
  );
  for (let second = 0; second <= recording.seconds; second += recording.clip_seconds) {
    const label = make("span", "", second ? `${second} s` : "0");
    label.style.left = share(second);
    $("seconds").append(label);
  }
}

/** Everything that depends on which run is shown. */
function drawRun() {
  $("clips").replaceChildren(
    ...steps().map((step, i) => {
      const button = make("button", "");
      button.type = "button";
      button.setAttribute("aria-label", `Clip ${i + 1}, until second ${Math.round(step.at)}`);
      button.addEventListener("click", () => {
        stop();
        chosen = i;
        render();
      });
      const start = i * recording.clip_seconds;
      button.style.left = share(start);
      button.style.width = share(step.at - start);
      return button;
    }),
  );
  for (const track of document.querySelectorAll("[data-model]")) {
    const marks = steps().flatMap((step) => {
      let start = step.at;
      return step.requests.flatMap(({ model, ms, answered }) => {
        const mark = place(make("i", answered ? "" : "cut"), start, start + ms / 1000);
        start += ms / 1000;
        return model === track.dataset.model ? [mark] : [];
      });
    });
    track.replaceChildren(...marks);
    if (track.dataset.model === "sarvam-105b") $("backup").hidden = !marks.length;
  }
  // Red stays until the call ends, as on the phone.
  let level = "listening";
  const parts = [["listening", 0]];
  for (const step of steps()) {
    if (level === "high" || step.risk.level === level) continue;
    level = step.risk.level;
    parts.push([level, ready(step)]);
  }
  $("phone").replaceChildren(
    ...parts.map(([shown, start], i) => {
      const part = place(make("b", "", LEVELS[shown]), start, parts[i + 1]?.[1] ?? length);
      part.dataset.level = shown;
      return part;
    }),
  );
}

function render() {
  const playing = now !== Infinity;
  if (playing) chosen = steps().findLastIndex((step) => ready(step) <= now);
  $("timeline").toggleAttribute("data-playing", playing);
  $("timeline").style.setProperty("--now", Math.min(now, length) / length);
  for (const part of document.querySelectorAll("[data-from]")) part.toggleAttribute("data-later", Number(part.dataset.from) > now);
  [...$("clips").children].forEach((button, i) => button.setAttribute("aria-pressed", i === chosen));
  setText($("play").querySelector("span"), playing ? "Stop" : "Play the call");
  $("play").toggleAttribute("data-on", playing);
  setText($("saying"), (playing && recording.lines.findLast(({ start }) => start <= now)?.text) || "");
  if (shown !== `${run} ${chosen}`) renderClip();
}

function renderClip() {
  shown = `${run} ${chosen}`;
  const step = steps()[chosen];
  $("clip").dataset.level = step?.risk.level ?? "listening";
  $("clip").toggleAttribute("data-empty", !step);
  if (!step) {
    setText($("clip-title"), "Listening to the first clip");
    setText($("clip-level"), "");
    return;
  }
  const { risk, requests } = step;
  setText($("clip-title"), `Clip ${chosen + 1} of ${steps().length}`);
  setText($("clip-level"), `${COLOURS[risk.level]}, score ${risk.score.toFixed(2)}`);
  setText($("heard"), step.text);

  const longest = Math.max(...Object.values(recording.runs).flat().map(({ ms }) => ms));
  $("spent").replaceChildren(
    ...requests.map(({ model, ms, answered }) => {
      const item = make("li", answered ? "" : "cut");
      const bar = make("i", "");
      bar.style.width = `${(100 * ms) / longest}%`;
      item.append(make("span", "", MODELS[model]), bar, make("span", "", answered ? inSeconds(ms) : `${inSeconds(ms)}, no answer`));
      return item;
    }),
  );
  if (!requests.some(({ model }) => model === "prism")) {
    const item = make("li", "rest");
    item.append(make("span", "", MODELS.prism), make("span", "", "resting after 3 failures, so nobody waited"));
    $("spent").children[0].after(item);
  }
  setText($("total"), `${inSeconds(step.ms)} in all. The next clip arrives after ${recording.clip_seconds} seconds.`);

  setText($("signs-title"), `What ${{ prism: "Prism", "sarvam-105b": "Sarvam 105B", words: "the word rules" }[step.checked_by]} found`);
  $("signs").replaceChildren(
    ...Object.entries(risk.signals).map(([sign, chance]) => {
      const row = make("tr", "");
      const name = make("th", "", SIGNS[sign]);
      name.scope = "row";
      const cell = make("td", "");
      const bar = make("i", "");
      bar.style.setProperty("--chance", chance);
      cell.append(bar, chance.toFixed(2));
      row.append(name, cell, make("td", "", recording.weights[sign].toFixed(2)));
      return row;
    }),
  );
  setText($("sum"), explain(step));
}

/** The same sum as in app/risk.py. */
function explain({ risk, checked_by }) {
  const { medium, high } = recording.levels;
  const used = Object.entries(risk.signals).filter(([, chance]) => chance >= 0.005);
  const sum = 1 - used.reduce((left, [sign, chance]) => left * (1 - recording.weights[sign] * chance), 1);
  const limits = `Yellow starts at ${medium}, red at ${high}.`;
  if (!used.length) return `No signs, so the score is 0. ${limits}`;
  const written = used.map(([sign, chance]) => `(1 − ${recording.weights[sign].toFixed(2)} × ${chance.toFixed(2)})`).join(" × ");
  const start = `1 − ${written} = ${sum.toFixed(2)}. ${limits}`;
  if (Math.abs(risk.score - sum) < 0.005) return start;
  if (checked_by !== "prism") {
    if (risk.score > sum) return `${start} But Sarvam 105B called it a scam, and that always means yellow, so it is ${risk.score.toFixed(2)}.`;
    return `${start} A backup never turns the screen red, so it stays at ${risk.score.toFixed(2)}.`;
  }
  // app/risk.py then uses the chance of a trick itself as the score, or just enough for yellow.
  const { trick } = risk.signals;
  const isTrick = trick >= 0.9 && (Math.abs(risk.score - trick) < 0.002 || risk.score === recording.levels.medium);
  const why = isTrick ? "Prism is also almost sure that the whole call is a trick" : "The call also fits a scam from the news";
  return `${start} ${why}, which raises it to ${risk.score.toFixed(2)}.`;
}

async function play() {
  now = 0;
  ended = 0;
  render();
  sound.currentTime = 0;
  try {
    await sound.play();
  } catch {
    stop();
    return;
  }
  const tick = () => {
    if (now === Infinity) return;
    if (sound.ended) ended ||= performance.now();
    now = ended ? recording.seconds + (performance.now() - ended) / 1000 : sound.currentTime;
    if (now >= length) {
      chosen = steps().length - 1;
      stop();
      return;
    }
    render();
    requestAnimationFrame(tick);
  };
  tick();
}

function stop() {
  sound.pause();
  now = Infinity;
  if (chosen < 0) chosen = 0;
  render();
}

function drawTimes(live) {
  const cell = (value) => make("td", "", value == null ? "–" : `${value} ms`);
  const rows = [...Object.entries(MODELS), ["clip", "The whole clip"]].map(([key, name]) => {
    const measured = recording.times[key];
    const here = key === "clip" ? live?.clip : live?.steps[LIVE_STEPS[key]];
    const row = make("tr", "");
    const head = make("th", "", name);
    head.scope = "row";
    if (here?.resting) head.append(make("small", "", "resting"));
    row.append(head, cell(measured.p50), cell(measured.p95), cell(here?.p50), cell(here?.p95));
    return row;
  });
  $("times").tBodies[0].replaceChildren(...rows);
}

async function showTimes() {
  const day = (date, options) => new Date(date).toLocaleString("en-IN", options);
  const { calls, times, after } = recording;
  setText(
    $("recorded"),
    `Recorded: this call, played ${calls.usual} times at its real speed (${times.clip.count} clips) from ${recording.place} on ${day(recording.date, { dateStyle: "long" })}. Sarvam 105B was measured in ${calls.without_prism} more calls with Prism switched off.`,
  );
  setText(
    $("after"),
    `After a warning, 105B wrote the summary for guardians in ${inSeconds(after.ms.summary)}, Mayura translated a line in ${inSeconds(after.ms.translation)} and Bulbul made the spoken warning in ${inSeconds(after.ms.voice)}. Each was measured once, and the check does not wait for them.`,
  );
  drawTimes(null);
  const live = await readJson("/api/timings").catch(() => null);
  if (!live) return setText($("live"), "This server did not send its times.");
  drawTimes(live);
  const since = day(live.since, { timeStyle: "short", dateStyle: "medium" });
  const count = live.clip.count;
  setText(
    $("live"),
    count
      ? `This server: ${count} ${count === 1 ? "clip" : "clips"} since it started on ${since}. It keeps numbers only, never words.`
      : `This server: no clips yet since it started on ${since}. The free server sleeps when nobody uses it, and then starts counting again.`,
  );
}

$("play").addEventListener("click", () => (now === Infinity ? play() : stop()));
$("which").addEventListener("change", ({ target }) => {
  stop();
  run = target.value;
  drawRun();
  render();
});

loadType("Latin");
loadType("Devanagari");
setText($("questions"), String(recording.questions));
drawSound();
drawRun();
render();
showTimes();
