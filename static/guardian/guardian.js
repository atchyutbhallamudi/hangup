import { $, languageMenu, newsSource, readJson, setList, setText, showLanguage } from "/site.js";

// The server tells this page when to look again. The page also looks by itself, in case it missed something.
const CALL_MS = 10000; // how often during a call
const QUIET_MS = 60000; // and when there is no call
// Some networks do not let the server's messages through. Then the page has to ask much more often.
const DEAF_CALL_MS = 2000;
const DEAF_QUIET_MS = 5000;
const SILENT_MS = 40000; // the server says something every 15 seconds, or the connection is broken
const FIRST_WAIT_MS = 1000; // before connecting again. It doubles with each failure, up to the longest.
const LONGEST_WAIT_MS = 30000;

const isIphone = /iPhone|iPad/.test(navigator.userAgent) && !navigator.standalone;
let site = {}; // words that several pages share, from site.json
let strings = {};
let page = {}; // the call page's wording, for the warning signs
let scams = {}; // the names of reported scams, from scams.json
let language = languageMenu(changeLanguage);

// What the page shows. Change these values, then call render().
let links = JSON.parse(localStorage.getItem("guarding") ?? "[]"); // the people this phone guards: { key, ward }
let states = []; // the server's latest answer for each of them
let invite = "";
let error = ""; // a key in strings.json
let note = ""; // the same, under the alert buttons
let timer = null;
let looking = null; // the look that is going on
let again = false; // something changed since it began
let connections = new AbortController(); // stops the open connections to the server
const hearing = new Set(); // the keys of the links whose connection works

async function api(path, key, options = {}) {
  const headers = { "X-Guardian-Key": key, "Content-Type": "application/json" };
  const body = options.body && JSON.stringify(options.body);
  const response = await fetch(path, { ...options, headers, body }).catch(() => {
    throw new Error("offline");
  });
  const answer = await response.json().catch(() => ({}));
  if (response.ok) return answer;
  const known = typeof answer.detail === "string" && answer.detail in strings[language];
  throw Object.assign(new Error(known ? answer.detail : "offline"), { status: response.status });
}

const words = (key, names = {}) =>
  strings[language][key].replace(/\{(\w+)\}/g, (_, name) => names[name] ?? "");

// An invitation is family.end.number.name.signature, and the name is in base64.
function invitedBy() {
  try {
    const name = atob(invite.split(".")[3].replace(/-/g, "+").replace(/_/g, "/"));
    return new TextDecoder().decode(Uint8Array.from(name, (letter) => letter.charCodeAt(0)));
  } catch {
    return "";
  }
}

/** The first letter as people see it. In Indian scripts it can be several characters long. */
function firstLetter(name) {
  const [first] = window.Intl?.Segmenter ? [...new Intl.Segmenter().segment(name)].map(({ segment }) => segment) : name;
  return (first ?? "").toUpperCase();
}

/** A call is red if the app is sure, or if any guardian says it is a scam. */
const isRed = (call) => !call.over && (call.level === "high" || call.choices.some((choice) => choice.scam));

/** The call that needs the guardian most: one still going on, and red before yellow. */
function currentCall() {
  const urgency = ({ call }) => (call.over ? 0 : isRed(call) ? 2 : 1);
  return states.filter((state) => state.call).sort((a, b) => urgency(b) - urgency(a))[0];
}

function render() {
  const shown = currentCall();
  const call = shown?.call;
  const ward = shown?.ward;
  showLanguage(language, site);
  const red = Boolean(call) && isRed(call);
  document.body.dataset.view = red ? "high" : call && !call.over ? "medium" : "idle";
  document.querySelectorAll("[data-text]").forEach((element) => setText(element, words(element.dataset.text)));
  setText($("error"), error && words(error));

  $("invited").hidden = !invite;
  const guarded = links.map((link) => link.ward).join(", ");
  setText($("guarding"), invite ? "" : guarded);
  $("person").hidden = invite ? false : Boolean(call) || !links.length;
  setText($("person"), firstLetter(invite ? invitedBy() : guarded));
  setText($("join-title"), words("joinTitle", { ward: invitedBy() }));
  $("join-form").hidden = isIphone; // joining here would use up the invitation before alerts can work
  $("paste").hidden = Boolean(invite) || links.length > 0;
  $("ready").hidden = Boolean(invite || call) || !links.length;
  setText($("ready-title"), words("readyTitle", { ward: guarded }));
  $("leave").hidden = Boolean(invite || (call && !call.over)) || !links.length;

  $("call").hidden = Boolean(invite) || !call;
  if (call) {
    setText($("call-title"), words(call.over ? "overTitle" : red ? "redTitle" : "askTitle", { ward }));
    setText($("call-about"), call.over ? words("overAbout", { ward }) : red ? words("redAbout", { ward }) : "");
    $("call-words").hidden = call.over;
    $("summary-box").hidden = !call.summary;
    setText($("summary"), call.summary);
    const signs = call.reasons.map((reason) => page[language].reasons[reason] ?? reason);
    if (call.dodged) signs.unshift(page[language].avoided);
    $("signs-box").hidden = !signs.length;
    setList($("signs"), signs);
    renderMatch(call.match);
    if (setList($("lines"), call.lines)) $("lines").scrollTop = $("lines").scrollHeight;

    const mine = call.choices.find((choice) => choice.you);
    const others = call.choices.filter((choice) => !choice.you);
    setText($("others"), others.map(({ name, scam }) => words(scam ? "otherScam" : "otherFine", { name })).join(" "));
    setText($("said"), mine && !call.over ? words(mine.scam ? "saidScam" : "saidFine", { ward }) : "");
    $("question").hidden = call.over || red || Boolean(mine);
    $("choices").hidden = call.over || mine?.scam === true;
    $("fine").hidden = red; // a red warning cannot be taken back
    $("scam").setAttribute("aria-pressed", mine?.scam === true);
    $("fine").setAttribute("aria-pressed", mine?.scam === false);
  }

  const canAlert = "PushManager" in window && "serviceWorker" in navigator;
  const on = states.length > 0 && states.every((state) => state.alerts);
  $("alerts").hidden = !(isIphone && invite) && (Boolean(invite || (call && !call.over)) || !links.length);
  setText($("alerts-about"), words(isIphone ? "iphone" : on ? "alertsOn" : "alertsOff"));
  $("alerts-on").hidden = on || !canAlert || isIphone;
  $("alerts-test").hidden = !on || isIphone;
  setText($("alerts-note"), note && words(note));
}

/** The reported scam that the call looks like, with the news story about it. */
function renderMatch(match) {
  $("match").hidden = !match;
  if (!match) return;
  setText($("match-label"), match.sure ? page[language].knownScam : page[language].couldBe);
  // A scam that is newer than this page only has its English name.
  setText($("match-name"), scams.names?.[match.id]?.[language] ?? match.name);
  $("match-source").hidden = !match.url;
  if (!match.url) return;
  setText($("in-the-news"), page[language].inTheNews);
  const link = $("match-source").querySelector("a");
  setText(link, newsSource(match, language));
  link.href = match.url;
}

/** Several calls at the same time become one more look, so an old answer never replaces a newer one. */
function look() {
  again = true;
  looking ??= (async () => {
    while (again) {
      again = false;
      await lookOnce();
    }
  })().finally(() => (looking = null));
  return looking;
}

async function lookOnce() {
  clearTimeout(timer);
  const before = currentCall()?.call.id;
  if (links.length) {
    try {
      const answers = await Promise.all(
        links.map((link) =>
          api(`/api/guardian?language=${language}`, link.key).catch((problem) => {
            if (problem.status === 401) return null; // the family removed this guardian
            throw problem;
          }),
        ),
      );
      if (answers.includes(null)) saveLinks(links.filter((_, place) => answers[place]));
      states = answers.filter(Boolean);
      if (error === "offline") error = "";
    } catch {
      error = "offline";
    }
  }
  const call = currentCall()?.call;
  if (call && !call.over && call.id !== before) navigator.vibrate?.([500, 200, 500]);
  render();
  schedule();
}

function schedule() {
  clearTimeout(timer);
  const call = currentCall()?.call;
  const deaf = links.some((link) => !hearing.has(link.key));
  const [during, quiet] = deaf ? [DEAF_CALL_MS, DEAF_QUIET_MS] : [CALL_MS, QUIET_MS];
  timer = setTimeout(() => !document.hidden && look(), call && !call.over ? during : quiet);
}

/** Keeps one connection open for each person this phone guards, while the page can be seen. */
function connect() {
  connections.abort();
  connections = new AbortController();
  hearing.clear();
  if (!document.hidden) links.forEach((link) => stayConnected(link.key, connections.signal));
}

async function stayConnected(key, signal) {
  let wait = FIRST_WAIT_MS;
  while (!signal.aborted) {
    const began = Date.now();
    await hear(key, signal).catch(() => {}); // until the connection ends or breaks
    if (signal.aborted) return;
    if (hearing.delete(key)) look(); // the server may have restarted, so do not wait for the slow timer
    if (Date.now() - began > LONGEST_WAIT_MS) wait = FIRST_WAIT_MS; // it worked well until now
    await new Promise((done) => setTimeout(done, wait * (0.5 + Math.random()))); // not all phones at once
    wait = Math.min(wait * 2, LONGEST_WAIT_MS);
  }
}

/** Looks again each time the server says so. EventSource cannot send the key in a header, so this uses fetch. */
async function hear(key, signal) {
  const connection = new AbortController();
  const stop = () => connection.abort();
  signal.addEventListener("abort", stop);
  let silence = setTimeout(stop, SILENT_MS);
  try {
    const headers = { "X-Guardian-Key": key };
    const response = await fetch("/api/guardian/news", { headers, signal: connection.signal });
    if (!response.ok) return;
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let rest = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) return;
      clearTimeout(silence);
      silence = setTimeout(stop, SILENT_MS);
      const messages = (rest + decoder.decode(value, { stream: true })).split("\n\n");
      rest = messages.pop(); // a message can arrive in two parts
      if (!hearing.has(key)) {
        hearing.add(key);
        schedule();
      }
      if (messages.some((message) => message.startsWith("event: look"))) look();
    }
  } finally {
    clearTimeout(silence);
    signal.removeEventListener("abort", stop);
  }
}

function saveLinks(list) {
  links = list;
  localStorage.setItem("guarding", JSON.stringify(links));
  connect();
}

async function decide(scam) {
  const shown = currentCall();
  const link = links[states.indexOf(shown)];
  try {
    await api("/api/guardian/decide", link.key, { method: "POST", body: { call: shown.call.id, scam } });
    error = "";
  } catch (problem) {
    error = problem.message;
  }
  await look();
}

/** Tells the server where to send alerts, and in which language. */
async function saveAlerts(subscription) {
  const { endpoint, keys } = subscription.toJSON();
  const body = { language, subscription: { endpoint, keys } };
  await Promise.all(links.map((link) => api("/api/guardian/alerts", link.key, { method: "PUT", body })));
}

async function turnOnAlerts() {
  if ((await Notification.requestPermission()) !== "granted") {
    note = "alertsBlocked";
    return;
  }
  try {
    const { pushManager } = await navigator.serviceWorker.ready;
    await (await pushManager.getSubscription())?.unsubscribe(); // it may belong to an older server key
    await saveAlerts(
      await pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: states[0].push_key }),
    );
    note = "";
  } catch {
    note = "alertsBlocked";
  }
}

function openInvite(text) {
  invite = text.match(/join=([\w.=-]+)/)?.[1] ?? "";
  error = invite ? "" : "inviteWrong";
}

$("join-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const body = { invite, name: $("name").value.trim(), language };
    const { key, ward } = await api("/api/guardian/join", "", { method: "POST", body });
    saveLinks([...links, { key, ward }]);
    error = "";
  } catch (problem) {
    error = problem.message;
    if (error === "offline") return render(); // keep the invitation, so they can try again
  }
  invite = "";
  history.replaceState(null, "", location.pathname);
  await look();
  window.scrollTo(0, 0);
});

$("paste-form").addEventListener("submit", (event) => {
  event.preventDefault();
  openInvite($("link").value);
  render();
});

$("scam").addEventListener("click", () => decide(true));
$("fine").addEventListener("click", () => decide(false));

$("alerts-on").addEventListener("click", async () => {
  await turnOnAlerts();
  await look();
});

$("alerts-test").addEventListener("click", async () => {
  const sent = await api("/api/guardian/test", links[0].key, { method: "POST" }).catch(() => ({}));
  note = sent.sent ? "testSent" : "offline";
  render();
});

$("leave").addEventListener("click", async () => {
  if (!confirm(words("leaveSure", { ward: links.map((link) => link.ward).join(", ") }))) return;
  await Promise.all(links.map((link) => api("/api/guardian", link.key, { method: "DELETE" }).catch(() => {})));
  saveLinks([]);
  states = [];
  render();
});

async function changeLanguage(choice) {
  language = choice;
  if (!strings[language]) return; // the page is still loading
  render();
  const registration = await navigator.serviceWorker?.getRegistration();
  const subscription = await registration?.pushManager?.getSubscription();
  if (subscription) await saveAlerts(subscription).catch(() => {});
  look();
}

async function load() {
  [site, strings, page, scams] = await Promise.all([
    readJson("/site.json"),
    readJson("strings.json"),
    readJson("/strings.json"),
    readJson("/scams.json").catch(() => ({})), // without it, scams have their English names
  ]);
  if (location.hash) openInvite(location.hash);
  window.addEventListener("hashchange", () => {
    openInvite(location.hash);
    render();
  });
  document.addEventListener("visibilitychange", () => {
    connect();
    if (!document.hidden) look();
  });
  navigator.serviceWorker?.register("worker.js").catch(() => {});
  connect();
  await look();
}

load().catch(() => ($("error").textContent = "Cannot reach the server."));
