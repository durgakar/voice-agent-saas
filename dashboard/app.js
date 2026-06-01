const API_BASE = (location.hostname === "localhost" || location.hostname === "127.0.0.1")
  ? "http://127.0.0.1:8000"
  : "";

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 3000);
}

function pill(ok, okText, badText) {
  const cls = ok ? "ok" : "bad";
  return `<span class="pill ${cls}">${ok ? okText : badText}</span>`;
}

function renderStatus(data) {
  const ready = data.ready;
  const plex = data.personaplex_check || {};
  const plexMode = (data.personaplex && data.personaplex.readiness_mode) || "—";
  const plexHost = data.personaplex
    ? `${data.personaplex.scheme}://${data.personaplex.host}:${data.personaplex.port}`
    : "—";

  document.getElementById("cards").innerHTML = `
    <div class="card">
      <div class="card-label">API</div>
      <div class="card-value">${pill(true, "Online", "Down")}</div>
      <div class="card-sub">v${data.version || "—"}</div>
    </div>
    <div class="card">
      <div class="card-label">Readiness</div>
      <div class="card-value">${pill(ready, "Ready", "Not ready")}</div>
      <div class="card-sub">PersonaPlex check: ${plexMode}</div>
    </div>
    <div class="card">
      <div class="card-label">Knowledge base</div>
      <div class="card-value">${data.rag?.total_chunks ?? 0}</div>
      <div class="card-sub">RAG chunks loaded</div>
    </div>
    <div class="card">
      <div class="card-label">Twilio</div>
      <div class="card-value">${pill(
        data.twilio?.public_base_url_configured,
        "Configured",
        "Not set"
      )}</div>
      <div class="card-sub">PUBLIC_BASE_URL for phone calls</div>
    </div>
  `;

  document.getElementById("meta").innerHTML = `
    <li><span class="k">PersonaPlex endpoint</span><span>${plexHost}</span></li>
    <li><span class="k">Voice prompt</span><span>${data.personaplex?.voice_prompt || "—"}</span></li>
    <li><span class="k">PersonaPlex probe</span><span>${plex.mode || "—"} ${plex.ok === false && plex.error ? `(${plex.error})` : ""}</span></li>
    <li><span class="k">API docs</span><span><a class="link" href="${API_BASE}/docs" target="_blank">Open Swagger ↗</a></span></li>
  `;

  document.getElementById("last-updated").textContent =
    "Updated " + new Date().toLocaleTimeString();
}

async function loadStatus() {
  const errEl = document.getElementById("load-error");
  errEl.textContent = "";
  try {
    const res = await fetch(`${API_BASE}/api/status`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    renderStatus(data);
  } catch (e) {
    errEl.textContent = "Could not reach API at " + API_BASE + " — start the backend on port 8000.";
    document.getElementById("cards").innerHTML = `
      <div class="card"><div class="card-label">API</div>
      <div class="card-value"><span class="pill bad">Offline</span></div></div>`;
  }
}

async function ingestKnowledge() {
  const text = document.getElementById("kb-text").value.trim();
  const docId = document.getElementById("kb-doc-id").value.trim() || "default";
  if (!text) {
    showToast("Enter knowledge text first.");
    return;
  }
  try {
    const res = await fetch(`${API_BASE}/internal/rag/ingest`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, doc_id: docId }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || res.statusText);
    showToast(`Added ${data.chunks_added} chunk(s). Total: ${data.total_chunks}`);
    loadStatus();
  } catch (e) {
    showToast("Ingest failed: " + e.message);
  }
}

document.getElementById("refresh").addEventListener("click", loadStatus);
document.getElementById("ingest-btn").addEventListener("click", ingestKnowledge);

loadStatus();
setInterval(loadStatus, 15000);
