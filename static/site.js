// Shared by every page: the language, the type for it and a few helpers.

// Each language with its own name and the Noto Sans font that has its letters.
export const LANGUAGES = {
  "en-IN": ["English", "Latin"],
  "hi-IN": ["हिन्दी", "Devanagari"],
  "te-IN": ["తెలుగు", "Telugu"],
  "ta-IN": ["தமிழ்", "Tamil"],
  "bn-IN": ["বাংলা", "Bengali"],
  "gu-IN": ["ગુજરાતી", "Gujarati"],
  "kn-IN": ["ಕನ್ನಡ", "Kannada"],
  "mr-IN": ["मराठी", "Devanagari"],
  "pa-IN": ["ਪੰਜਾਬੀ", "Gurmukhi"],
  "ml-IN": ["മലയാളം", "Malayalam"],
  "od-IN": ["ଓଡ଼ିଆ", "Oriya"],
};

export const $ = (id) => document.getElementById(id);

/** Sarvam says od for Odia, browsers say or. */
export const browserCode = (language) => language.replace("od-", "or-");

export async function readJson(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error("Cannot reach the server.");
  return response.json();
}

// Only touch the page when something changed, so screen readers do not repeat themselves.
export function setText(element, text) {
  if (element.textContent !== text) element.textContent = text;
}

/** Returns true if the list changed. */
export function setList(list, items) {
  if (JSON.stringify([...list.children].map((item) => item.textContent)) === JSON.stringify(items)) return false;
  list.replaceChildren(...items.map((text) => Object.assign(document.createElement("li"), { textContent: text })));
  return true;
}

export function savedLanguage() {
  const browser = navigator.languages.map((code) => `${code.slice(0, 2)}-IN`.replace("or-", "od-"));
  return [localStorage.getItem("language"), ...browser].find((code) => code in LANGUAGES) ?? "en-IN";
}

/** Fills the language menu. Calls choose(language) when the visitor picks another one. */
export function languageMenu(choose) {
  const menu = $("language");
  menu.replaceChildren(...Object.entries(LANGUAGES).map(([code, [name]]) => new Option(name, code)));
  menu.value = savedLanguage();
  menu.addEventListener("change", () => {
    localStorage.setItem("language", menu.value);
    choose(menu.value);
  });
  return menu.value;
}

/** Shows the page's shared words, which are in site.json, in this language. */
export function showLanguage(language, site) {
  document.documentElement.lang = browserCode(language);
  for (const element of document.querySelectorAll("[data-site]")) setText(element, site[language][element.dataset.site]);
  for (const button of document.querySelectorAll(".switches button")) button.title = button.textContent;
  loadType(LANGUAGES[language][1]);
}

/** Shows the words of scams.json. data-word is a group and a key, such as "letter.title". */
export function showWords(language, scams) {
  for (const element of document.querySelectorAll("[data-word]")) {
    const [group, key] = element.dataset.word.split(".");
    setText(element, scams[group]?.[key][language] ?? "");
  }
}

/** Instrument Sans for Latin letters and Noto Sans for the rest. Until they arrive, the page uses the system's fonts. */
export function loadType(script) {
  const fonts = script === "Latin" ? ["Instrument Sans"] : ["Instrument Sans", `Noto Sans ${script}`];
  document.documentElement.style.setProperty("--script", `"${fonts.at(-1)}"`);
  for (const font of fonts) {
    const id = `font-${font.replaceAll(" ", "-")}`;
    if ($(id)) continue;
    const href = `https://fonts.googleapis.com/css2?family=${font.replaceAll(" ", "+")}:wght@400..700&display=swap`;
    document.head.append(Object.assign(document.createElement("link"), { id, rel: "stylesheet", href }));
  }
}

/** Two buttons in the top bar: dark mode, and the sound of buttons. Their names are in site.json too. */
function addSwitch(key, name, isOn, on, off, press) {
  const button = Object.assign(document.createElement("button"), { type: "button", title: name });
  button.innerHTML = `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><g class="on">${on}</g><g class="off">${off}</g></svg><span class="sr-only" data-site="${key}">${name}</span>`;
  const show = () => button.setAttribute("aria-pressed", isOn());
  button.addEventListener("click", () => {
    press();
    show();
  });
  addEventListener("theme", show);
  addEventListener("storage", show);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", show);
  show();
  document.querySelector(".switches").append(button);
}

const isDark = () => document.documentElement.dataset.theme === "dark";
const hasSound = () => localStorage.getItem("sounds") !== "off";

const SUN = '<circle cx="12" cy="12" r="4" /><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" />';
const MOON = '<path d="M20.5 14.2A8.7 8.7 0 0 1 9.8 3.5a8.7 8.7 0 1 0 10.7 10.7z" />';
const SPEAKER = '<path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z" />';

addSwitch("darkMode", "Dark mode", isDark, SUN, MOON, () => {
  localStorage.setItem("theme", isDark() ? "light" : "dark");
  dispatchEvent(new Event("theme"));
});
addSwitch("sounds", "Button sounds", hasSound, `${SPEAKER}<path d="M15.5 9a4.2 4.2 0 0 1 0 6M18.3 6.5a8 8 0 0 1 0 11" />`, `${SPEAKER}<path d="m16 9.5 5 5M21 9.5l-5 5" />`, () => {
  localStorage.setItem("sounds", hasSound() ? "off" : "on");
  tap().catch(() => {});
});

// The sound of a button: a short, quiet tap. It is made here, so there is no file to load.
let speaker = null;
let lastTap = null;

/** Silent during a call: the microphone would hear it, and it could cover the spoken warning. */
async function tap() {
  if (!hasSound() || document.body.hasAttribute("data-live")) return;
  speaker ??= new AudioContext();
  await speaker.resume();
  const start = speaker.currentTime + 0.005;
  const volume = new GainNode(speaker, { gain: 0 });
  volume.gain.setValueAtTime(0.0001, start);
  volume.gain.exponentialRampToValueAtTime(0.14, start + 0.003);
  volume.gain.exponentialRampToValueAtTime(0.0001, start + 0.07);
  const tone = new OscillatorNode(speaker, { type: "triangle", frequency: 620 });
  tone.frequency.setValueAtTime(620, start);
  tone.frequency.exponentialRampToValueAtTime(260, start + 0.06);
  tone.connect(volume).connect(speaker.destination);
  tone.start(start);
  tone.stop(start + 0.08);
  lastTap = tone;
  tone.onended = () => lastTap === tone && speaker.suspend(); // so nothing stays open during a call
}

// This runs before the button does its work, so "Start listening" still has a sound.
const withSound = ({ target }) => {
  if (target.closest("button, .button, summary, .roles a")) tap().catch(() => {});
};
document.addEventListener("click", withSound, { capture: true });

// For people who use the keyboard: jump over the top bar.
const main = document.querySelector("main");
main.tabIndex = -1;
const skip = Object.assign(document.createElement("a"), { className: "skip", href: "#main", textContent: "Skip to the main part" });
skip.dataset.site = "skip";
skip.addEventListener("click", (event) => {
  event.preventDefault(); // the address must not change: guardian invitations are in it
  main.focus();
});
document.body.prepend(skip);

/**
 * The server can have one access code for every visitor (open_code in /api/health). Shows it in each .open-code.
 * There, [data-copy] copies it, [data-use] keeps it for this browser, and in a code form one press fills it in.
 */
export function showOpenCode(code) {
  if (!code) return;
  for (const box of document.querySelectorAll(".open-code")) {
    box.hidden = false;
    setText(box.querySelector("b"), code);
    const form = box.closest("form");
    if (form) {
      box.addEventListener("click", () => {
        form.querySelector("input").value = code;
        form.requestSubmit();
      });
      continue;
    }
    box.querySelector("[data-use]")?.addEventListener("click", () => localStorage.setItem("code", code));
    const copy = box.querySelector("[data-copy]");
    copy.addEventListener("click", async () => {
      await navigator.clipboard.writeText(code);
      const [label, done] = copy.children; // "Copy the code" and "Copied"
      label.hidden = true;
      done.hidden = false;
    });
  }
}

/** "The Tribune, 16 December 2026" */
export function newsSource({ publisher, date }, language) {
  const day = new Date(date).toLocaleDateString(browserCode(language), { dateStyle: "long", timeZone: "UTC" });
  return `${publisher}, ${day}`;
}
