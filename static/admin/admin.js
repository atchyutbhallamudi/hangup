import { $, loadType } from "/site.js";

let password = ""; // only kept while this page is open, and sent in the request body, never in the address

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

$("sign-in").addEventListener("submit", async (event) => {
  event.preventDefault();
  password = $("password").value;
  const today = await ask($("sign-in"), "usage"); // the server only answers if the password is right
  if (!today) return;
  $("password").value = "";
  open(true);
  showUsage(today);
  $("name").focus();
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
