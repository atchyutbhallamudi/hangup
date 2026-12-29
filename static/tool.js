// Shared by "Check a letter" and "Tell us what happened": the words, the access code and requests to the server.
import { $, languageMenu, readJson, setText, showLanguage, showOpenCode, showWords } from "/site.js";

const WAIT_MS = 75_000; // the server gives up after about 40 seconds, but the free one may have to wake up first

let page = ""; // "letter" or "story": this page's words in scams.json
let draw = () => {};
let code = localStorage.getItem("code") ?? "";
let codeWrong = false;
let needsCode = false; // this server only works for people with an access code
let site = null; // words that several pages share, from site.json
let strings = {}; // the call page's words, from strings.json

export let language = "en-IN";
export let scams = {}; // scams.json: this page's words, and the names of reported scams

/** This page's words, in the language of the menu. */
export const say = (key) => scams[page][key][language];
/** Words from the call page. */
export const callWords = (key) => strings[language][key];
export const sentences = (text) => text.split(/(?<=[.!?।])\s+/);
export const isLocked = () => needsCode && !code;
/** Fails if the server would refuse the code, so nobody speaks for a minute in vain. */
export const checkCode = () => (needsCode ? api("/api/code") : null);

/** The server's answer. Anything that is not a proper answer is an error, so it can never look like a calm result. */
export async function api(path, options = {}) {
  const headers = { ...options.headers, "X-Access-Code": code };
  const response = await fetch(path, { ...options, headers, signal: AbortSignal.timeout(WAIT_MS) }).catch(() => {
    throw new Error("Cannot reach the server.");
  });
  const body = await response.json().catch(() => null);
  if (!response.ok || !body) {
    const detail = typeof body?.detail === "string" ? body.detail : "The server could not answer.";
    throw Object.assign(new Error(detail), { status: response.status });
  }
  return body;
}

export const postJson = (path, data) =>
  api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });

/** True if the server refused the code. The page then asks for another one. */
export function isRefused({ status }) {
  if (status !== 401) return false;
  forgetCode();
  codeWrong = true;
  return true;
}

/** Why it did not work, to show under the page's own sentence. */
export function reason(problem) {
  // The second sentence of limitReached is about calls.
  return problem.status === 429 ? () => sentences(callWords("limitReached"))[0] : () => problem.message;
}

function forgetCode() {
  code = "";
  localStorage.removeItem("code");
}

/**
 * Shows the words, the code form and the example button. Each page then shows its own parts.
 * hasExample: the example is on the screen. canOpen: there is nothing of the person's own that it would replace.
 */
export function drawTool({ hasExample, canOpen }) {
  $("example").dataset.site = hasExample ? "exampleEnd" : "example";
  showLanguage(language, site);
  showWords(language, scams);
  for (const element of document.querySelectorAll("[data-text]")) setText(element, callWords(element.dataset.text));
  $("example-note").hidden = !hasExample;
  $("example").hidden = !hasExample && !canOpen;
  $("example").disabled = false;
  $("example").classList.toggle("second", hasExample || !isLocked()); // the main button for a visitor without a code
  $("code-form").hidden = !isLocked() || hasExample;
  setText($("code-help"), sentences(site[language].codeHelp)[0]); // the second sentence is about the practice call
  $("change-code").hidden = !needsCode || isLocked() || hasExample || document.body.hasAttribute("data-busy");
  setText($("error"), codeWrong && !hasExample ? callWords("codeWrong") : "");
}

export async function startTool(name, render) {
  page = name;
  draw = render;
  language = languageMenu((choice) => {
    language = choice;
    if (site) draw();
  });
  try {
    const [shared, words, names, health] = await Promise.all([
      readJson("/site.json"),
      readJson("/strings.json"),
      readJson("/scams.json"),
      api("/api/health"),
    ]);
    strings = words;
    scams = names;
    needsCode = health.needs_code;
    showOpenCode(health.open_code);
    site = shared;
    const notes = {
      mock: "Practice mode: answers are fake and no credits are used.",
      missing_key: "No API key found. Add SARVAM_API_KEY to .env, or set MOCK_SARVAM=true.",
    };
    $("mode").textContent = notes[health.mode] ?? "";
    $("mode").hidden = !notes[health.mode];
    draw();
  } catch (problem) {
    $("error").textContent = problem.message;
  }
}

$("code-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  // People may type spaces or a long dash between the parts.
  code = $("code").value.toUpperCase().replace(/[^A-Z0-9]+/g, "-").replace(/^-|-$/g, "");
  codeWrong = false;
  try {
    await api("/api/code");
  } catch (problem) {
    isRefused(problem);
  }
  if (code) localStorage.setItem("code", code);
  draw();
});

$("change-code").addEventListener("click", () => {
  forgetCode();
  draw();
  $("code").value = "";
  $("code").focus();
});
