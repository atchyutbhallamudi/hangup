import { $, loadType } from "/site.js";

const LOOK_MS = 20_000; // how often to look for new requests while this page is on the screen
const USUAL_MINUTES = 30;

let password = ""; // only kept while this page is open, and sent in the request body, never in the address
let pushKey = "";
let requests = [];

/** Asks the server. A problem is shown in the form that asked. */
async function ask(form, path, data = {}) {
  const problem = form.querySelector(".notice");
  problem.textContent = "";
  try {
    const response = await fetch(`/api/admin/${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password, ...data }),
    });
    const body = await response.json();
    if (response.ok) return body;
    problem.textContent = typeof body.detail === "string" ? body.detail : "Please check what you typed.";
  } catch {
    problem.textContent = "Cannot reach the server.";
  }
  return null;
}

function open(signedIn) {
  if (!signedIn) password = "";
  $("sign-in").hidden = signedIn;
  $("desk").hidden = !signedIn;
  $("lock").hidden = !signedIn;
  $("made").hidden = true;
}

function showUsage({ people, blocked }) {
  $("people").replaceChildren(
    ...people.map(({ name, used, minutes }) => {
      const person = document.createElement("tr");
      person.className = used >= minutes ? "full" : "";
      person.style.setProperty("--used", `${Math.min(100, (used / minutes) * 100)}%`);
      for (const text of [name, `${used} of ${minutes}`, ""]) person.insertCell().textContent = text;
      person.lastChild.append(Object.assign(document.createElement("div"), { className: "meter" }));
      return person;
    }),
  );
  $("usage").hidden = !people.length;
  $("nobody").hidden = people.length > 0;
  $("blocked").textContent = blocked.join(", ") || "Nobody.";
}

const make = (tag, properties = {}, ...children) => {
  const element = Object.assign(document.createElement(tag), properties);
  element.append(...children);
  return element;
};

/** One person who waits, with the two answers. The code then shows up on their own screen. */
function waitingPerson({ number, name, about, asked, code_name }) {
  const minutes = make("input", { type: "number", min: 1, max: 1440, value: USUAL_MINUTES, required: true, id: `minutes-${number}` });
  const form = make(
    "form",
    {},
    make("p", {}, make("strong", { textContent: name }), make("small", { textContent: new Date(asked).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) })),
    make("p", { className: "about", textContent: about }),
    make("div", {}, make("label", { htmlFor: minutes.id, textContent: "Minutes a day" }), minutes, make("button", { type: "submit", textContent: "Give a code" }), make("button", { type: "button", className: "second", textContent: "Say no", onclick: () => answer(number, 0) })),
  );
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    answer(number, Number(minutes.value));
  });
  form.setAttribute("aria-label", `${name}, ${code_name}`);
  return make("li", {}, form);
}

function showRequests(answer) {
  if (!answer) return;
  pushKey = answer.push_key;
  const now = JSON.stringify(answer.requests);
  if (now === JSON.stringify(requests)) return; // nobody loses what they are typing
  requests = answer.requests;
  const waiting = requests.filter(({ minutes }) => minutes === null);
  const answered = requests.filter(({ minutes }) => minutes !== null);
  $("waiting").replaceChildren(...waiting.map(waitingPerson));
  $("none").hidden = waiting.length > 0;
  $("answered").hidden = !answered.length;
  $("answers").replaceChildren(
    ...answered.map(({ name, code_name, minutes, about }) =>
      make("li", {}, make("strong", { textContent: name }), ` ${minutes ? `${code_name}, ${minutes} minutes a day` : "No code"}`, make("small", { textContent: about })),
    ),
  );
  document.title = waiting.length ? `(${waiting.length}) HangUp admin` : "HangUp admin";
}

const answer = async (number, minutes) => showRequests(await ask($("asked"), "answer", { number, minutes }));
const look = async () => showRequests(await ask($("asked"), "requests"));

setInterval(() => {
  if (password && document.visibilityState === "visible") look();
}, LOOK_MS);

/** Whether this device already gets alerts. The button only shows where the browser can do it. */
async function showAlerts() {
  if (!("PushManager" in window && "serviceWorker" in navigator)) return;
  const registration = await navigator.serviceWorker.register("worker.js");
  const on = Notification.permission === "granted" && Boolean(await registration.pushManager.getSubscription());
  $("alerts").hidden = on;
  $("alerts-on").hidden = !on;
}

$("alerts").addEventListener("click", async () => {
  const problem = $("asked").querySelector(".notice");
  if ((await Notification.requestPermission()) !== "granted") {
    problem.textContent = "Alerts are blocked. Allow notifications for this page in your browser, then try again.";
    return;
  }
  try {
    const { pushManager } = await navigator.serviceWorker.ready;
    await (await pushManager.getSubscription())?.unsubscribe(); // it may belong to an older server key
    const { endpoint, keys } = (await pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: pushKey })).toJSON();
    if (!(await ask($("asked"), "alerts", { subscription: { endpoint, keys } }))) await (await pushManager.getSubscription())?.unsubscribe();
  } catch {
    problem.textContent = "This browser could not turn on alerts.";
  }
  showAlerts();
});

$("sign-in").addEventListener("submit", async (event) => {
  event.preventDefault();
  password = $("password").value;
  const today = await ask($("sign-in"), "usage"); // the server only answers if the password is right
  if (!today) return;
  $("password").value = "";
  open(true);
  showUsage(today);
  await look();
  showAlerts();
});

$("lock").addEventListener("click", () => {
  open(false);
  $("password").focus();
});

$("make").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("made").hidden = true;
  const made = await ask($("make"), "code", { name: $("name").value, minutes: Number($("minutes").value) });
  if (!made) return;
  $("who").textContent = made.code.split("-")[0]; // the name to use in BLOCKED_CODES
  $("code").textContent = made.code;
  $("copy").textContent = "Copy the code";
  $("made").hidden = false;
});

$("copy").addEventListener("click", async () => {
  await navigator.clipboard.writeText($("code").textContent);
  $("copy").textContent = "Copied";
});

$("refresh").addEventListener("click", async () => {
  const today = await ask($("make"), "usage");
  if (today) showUsage(today);
});

loadType("Latin");
