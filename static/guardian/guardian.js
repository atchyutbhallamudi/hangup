const CALL_MS = 2000; // how often to ask for new lines during a call
const QUIET_MS = 5000; // and when there is no call

const $ = (id) => document.getElementById(id);
const isIphone = /iPhone|iPad/.test(navigator.userAgent) && !navigator.standalone;
let strings = {};
let page = {}; // the call page's wording, for the warning signs
let scams = {}; // the names of reported scams, from scams.json
let language = "en-IN";

// What the page shows. Change these values, then call render().
let links = JSON.parse(localStorage.getItem("guarding") ?? "[]"); // the people this phone guards: { key, ward }
let states = []; // the server's latest answer for each of them
let invite = "";
let error = ""; // a key in strings.json
let note = ""; // the same, under the alert buttons
let timer = null;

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

function setText(element, text) {
  if (element.textContent !== text) element.textContent = text;
}

function setList(list, items) {
  if (JSON.stringify([...list.children].map((item) => item.textContent)) === JSON.stringify(items)) return;
  list.replaceChildren(...items.map((text) => Object.assign(document.createElement("li"), { textContent: text })));
  list.scrollTop = list.scrollHeight;
}

// An invitation is family.end.number.name.signature, and the name is in base64.
function invitedBy() {
  try {
    const name = atob(invite.split(".")[3].replace(/-/g, "+").replace(/_/g, "/"));
    return new TextDecoder().decode(Uint8Array.from(name, (letter) => letter.charCodeAt(0)));
  } catch {
    return "";
  }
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
  document.documentElement.lang = language.replace("od-", "or-");
  const red = Boolean(call) && isRed(call);
  document.body.dataset.view = red ? "high" : call && !call.over ? "medium" : "idle";
  document.querySelectorAll("[data-text]").forEach((element) => setText(element, words(element.dataset.text)));
  setText($("error"), error && words(error));

  $("invited").hidden = !invite;
  setText($("join-title"), words("joinTitle", { ward: invitedBy() }));
  $("join-form").hidden = isIphone; // joining here would use up the invitation before alerts can work
  $("paste").hidden = Boolean(invite) || links.length > 0;
  $("ready").hidden = Boolean(invite || call) || !links.length;
  setText($("ready-title"), words("readyTitle", { ward: links.map((link) => link.ward).join(", ") }));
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
    setList($("lines"), call.lines);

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
  const day = new Date(match.date).toLocaleDateString(document.documentElement.lang, { dateStyle: "long", timeZone: "UTC" });
  setText(link, `${match.publisher}, ${day}`);
  link.href = match.url;
}

async function look() {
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
  clearTimeout(timer);
  timer = setTimeout(() => !document.hidden && look(), call && !call.over ? CALL_MS : QUIET_MS);
}

function saveLinks(list) {
  links = list;
  localStorage.setItem("guarding", JSON.stringify(links));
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

$("language").addEventListener("change", async ({ target }) => {
  language = target.value;
  localStorage.setItem("language", language);
  render();
  const registration = await navigator.serviceWorker?.getRegistration();
  const subscription = await registration?.pushManager?.getSubscription();
  if (subscription) await saveAlerts(subscription).catch(() => {});
  look();
});


async function load() {
  const read = async (path) => (await fetch(path)).json();
  [strings, page, scams] = await Promise.all([
    read("strings.json"),
    read("../strings.json"),
    read("../scams.json").catch(() => ({})), // without it, scams have their English names
  ]);
  for (const code of Object.keys(strings)) {
    const plain = code.slice(0, 2).replace("od", "or");
    const name = new Intl.DisplayNames(plain, { type: "language" }).of(plain);
    $("language").append(new Option(name, code));
  }
  const browser = navigator.languages.map((code) => `${code.slice(0, 2)}-IN`.replace("or-", "od-"));
  language = [localStorage.getItem("language"), ...browser].find((code) => code in strings) ?? "en-IN";
  $("language").value = language;
  if (location.hash) openInvite(location.hash);
  window.addEventListener("hashchange", () => {
    openInvite(location.hash);
    render();
  });
  document.addEventListener("visibilitychange", () => !document.hidden && look());
  navigator.serviceWorker?.register("worker.js").catch(() => {});
  await look();
}

load().catch(() => ($("error").textContent = "Cannot reach the server."));
