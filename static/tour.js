// The tour for a first visit: an arrow points at one thing after the other and says what to click.

import { $, setText } from "/site.js";

const GAP = 76; // room for the arrow between the thing and the note
const EDGE = 12; // the note stays this far from the edge of the screen
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

// What the arrow points at, and the key of its words in site.json.
const STEPS = [
  ["#see", "tourDemo"],
  ["#try", "tourTry"],
  ["#open-code", "openCode"],
  [".roles", "tourUse"],
  [".tools", "tourMore"],
  ["#app", "tourApp"],
  [".language", "tourLanguage"],
];

let steps = []; // without the things that this page does not show now
let words = {};
let at = -1; // the step that shows, or -1
let next = 0; // where the tour goes on after the video

const tour = $("tour");
const note = tour.querySelector(".note");
const target = () => document.querySelector(steps[at][0]);

/** The part of it that is in the light. When all of it is too high for the screen, that is its first link or title. */
function lit() {
  const room = innerHeight - document.querySelector(".top").offsetHeight - GAP - note.offsetHeight - 2 * EDGE;
  const parts = [target(), target().querySelector("a"), target().querySelector("strong")].filter(Boolean);
  return parts.find((part) => part.offsetHeight <= room) ?? parts.at(-1);
}

/** True for someone who has not seen the tour and has not set up the app. */
export function isNew() {
  const guards = JSON.parse(localStorage.getItem("guarding") ?? "[]").length > 0; // the list stays when it is empty
  return !localStorage.getItem("tour") && !localStorage.getItem("code") && !guards;
}

export function startTour(from = 0) {
  steps = STEPS.filter(([thing]) => !document.querySelector(thing).hidden);
  at = from;
  next = 0;
  show();
}

/** After the first video, the tour goes on with the next arrow. */
export function resumeTour() {
  if (next && at < 0 && document.visibilityState === "visible") startTour(next);
}

/** Shows the words in this language. It is also called when the visitor chooses another one. */
export function renderTour(translated) {
  words = translated;
  if (at >= 0) render();
}

function stop() {
  at = -1;
  tour.hidden = true;
  localStorage.setItem("tour", "seen");
}

function render() {
  const key = steps[at][1];
  setText($("tour-title"), words[key]);
  setText($("tour-text"), words[`${key}Text`]);
  setText($("tour-count"), `${at + 1} / ${steps.length}`);
  setText($("tour-next"), at === steps.length - 1 ? words.done : words.next);
  $("tour-back").hidden = at === 0;
  place();
}

function show() {
  tour.hidden = false;
  render();
  const { top, height } = lit().getBoundingClientRect();
  const needed = height + GAP + note.offsetHeight + EDGE;
  const bar = document.querySelector(".top").offsetHeight + EDGE;
  // Scroll only as far as needed to have the thing, the arrow and the note on the screen.
  const wanted = Math.max(bar, Math.min(top, innerHeight - needed));
  const inBar = target().closest(".top");
  if (!inBar && Math.abs(top - wanted) > 1) scrollBy({ top: top - wanted, behavior: calm ? "auto" : "smooth" });
  const pointer = tour.querySelector(".pointer");
  pointer.classList.remove("new");
  void pointer.getBoundingClientRect(); // so the arrow is drawn again
  pointer.classList.add("new");
  note.focus({ preventScroll: true });
}

/** Puts the light, the arrow and the note where the thing is now. */
function place() {
  if (at < 0) return;
  const { left, top, width, height } = lit().getBoundingClientRect();
  Object.assign(tour.querySelector(".spot").style, { left: `${left - 6}px`, top: `${top - 6}px`, width: `${width + 12}px`, height: `${height + 12}px` });
  const middle = left + Math.min(width / 2, 180);
  const x = Math.max(EDGE, Math.min(middle - 40, innerWidth - note.offsetWidth - EDGE));
  const y = Math.min(top + height + GAP, innerHeight - note.offsetHeight - EDGE);
  Object.assign(note.style, { left: `${x}px`, top: `${y}px` });
  // From the note's top edge, in a bow, up to the thing. It starts to the side, so that it is not a plain line.
  const from = { x: Math.max(x + 28, Math.min(middle + 70, x + note.offsetWidth - 28)), y: y - 6 };
  const to = { x: middle, y: top + height + 14 };
  const room = from.y - to.y;
  const line = tour.querySelector(".line");
  line.setAttribute("pathLength", 1);
  line.setAttribute("d", `M${from.x} ${from.y}C${from.x} ${from.y - room * 0.6} ${to.x} ${to.y + room * 0.7} ${to.x} ${to.y}`);
  tour.querySelector(".tip").setAttribute("d", `M${to.x - 9} ${to.y + 11}L${to.x} ${to.y}L${to.x + 9} ${to.y + 11}`);
  tour.querySelector(".pointer").style.visibility = room > 24 ? "" : "hidden";
}

function go(step) {
  if (step < 0) return;
  if (step >= steps.length) {
    stop();
    scrollTo({ top: 0, behavior: calm ? "auto" : "smooth" }); // back to the two buttons to start with
    return;
  }
  at = step;
  show();
}

$("tour-next").addEventListener("click", () => go(at + 1));
$("tour-back").addEventListener("click", () => go(at - 1));
$("tour-skip").addEventListener("click", stop);
addEventListener("scroll", place, { passive: true });
addEventListener("resize", place);
new ResizeObserver(place).observe(document.body);

// The thing in the light works as always. A click anywhere else must not open something by accident.
document.addEventListener("click", (event) => {
  if (at < 0 || note.contains(event.target)) return;
  if (!target().contains(event.target)) {
    event.preventDefault();
    event.stopPropagation();
    return;
  }
  // The note follows into the new language, and the tour goes on after copying the code.
  if (target().matches(".language") || event.target.closest("[data-copy]")) return;
  const seen = at;
  stop();
  if (seen === 0) next = 1;
}, { capture: true });

document.addEventListener("keydown", (event) => {
  if (at < 0) return;
  if (event.key === "Escape") stop();
  if (event.target.closest("select")) return;
  if (event.key === "ArrowRight") go(at + 1);
  if (event.key === "ArrowLeft") go(at - 1);
});
// The Tab key stays with the note and the thing it is about.
document.addEventListener("focusin", (event) => {
  if (at >= 0 && !note.contains(event.target) && !target().contains(event.target)) note.focus({ preventScroll: true });
});
