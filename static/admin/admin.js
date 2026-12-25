const $ = (id) => document.getElementById(id);

// The password is only kept in the box on this page, and sent in the request body, never in the address.
async function ask(path, data = {}) {
  $("error").textContent = "";
  try {
    const response = await fetch(`/api/admin/${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password: $("password").value, ...data }),
    });
    const body = await response.json();
    if (response.ok) return body;
    $("error").textContent = typeof body.detail === "string" ? body.detail : "Please check what you typed.";
  } catch {
    $("error").textContent = "Cannot reach the server.";
  }
  return null;
}

$("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("result").hidden = true;
  const made = await ask("code", { name: $("name").value, minutes: Number($("minutes").value) });
  if (!made) return;
  $("who").textContent = made.code.split("-")[0]; // the name to use in BLOCKED_CODES
  $("code").textContent = made.code;
  $("copy").textContent = "Copy the code";
  $("result").hidden = false;
});

$("copy").addEventListener("click", async () => {
  await navigator.clipboard.writeText($("code").textContent);
  $("copy").textContent = "Copied";
});

$("refresh").addEventListener("click", async () => {
  const today = await ask("usage");
  if (!today) return;
  const rows = today.people.map(({ name, used, minutes }) => {
    const row = document.createElement("tr");
    for (const text of [name, `${used} min`, `${minutes} min`]) row.insertCell().textContent = text;
    return row;
  });
  $("people").replaceChildren(...rows);
  document.querySelector("table").hidden = !rows.length;
  $("nobody").hidden = rows.length > 0;
  $("blocked").textContent = today.blocked.join(", ") || "none";
});
