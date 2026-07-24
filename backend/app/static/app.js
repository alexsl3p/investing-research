// Interactive actions calling the JSON API. Session cookie authenticates.
async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}

function show(el, html, cls = "ok") {
  el.innerHTML = `<div class="banner ${cls}">${html}</div>`;
}

function esc(s) {
  const d = document.createElement("div");
  d.textContent = s ?? "";
  return d.innerHTML;
}

// ---------- add material ----------
const addForm = document.getElementById("add-form");
if (addForm) {
  addForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const out = document.getElementById("add-result");
    const btn = addForm.querySelector("button");
    btn.disabled = true;
    try {
      const body = { input: document.getElementById("add-input").value };
      const kind = document.getElementById("add-kind").value;
      if (kind) body.kind = kind;
      const data = await api("/api/items", { method: "POST", body: JSON.stringify(body) });
      let msg = data.duplicate
        ? `Этот материал уже есть: <a href="/items/${data.item.id}">открыть</a>`
        : `Добавлено (${esc(data.detection.kind)}): <a href="/items/${data.item.id}">открыть</a>. Обработка запущена в фоне.`;
      if (data.suggestions && data.suggestions.length) {
        msg += `<br>В тексте найдены ссылки — добавить их отдельными источниками?<br>` +
          data.suggestions.map(u =>
            `<button class="secondary small-btn" onclick="addUrl('${esc(u)}')">${esc(u)}</button>`).join(" ");
      }
      show(out, msg, data.duplicate ? "warn" : "ok");
      document.getElementById("add-input").value = "";
      pollJobs(out);
    } catch (err) { show(out, esc(err.message), "error"); }
    btn.disabled = false;
  });
  const fileInput = document.getElementById("add-file");
  fileInput?.addEventListener("change", async () => {
    const out = document.getElementById("add-result");
    if (!fileInput.files.length) return;
    const fd = new FormData();
    fd.append("file", fileInput.files[0]);
    try {
      const res = await fetch("/api/items/upload", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      show(out, `Файл добавлен: <a href="/items/${data.item.id}">открыть</a>. Обработка запущена.`);
      pollJobs(out);
    } catch (err) { show(out, esc(err.message), "error"); }
    fileInput.value = "";
  });
}

async function addUrl(url) {
  const out = document.getElementById("add-result");
  try {
    const data = await api("/api/items", { method: "POST", body: JSON.stringify({ input: url }) });
    show(out, `Добавлено: <a href="/items/${data.item.id}">открыть</a>`);
  } catch (err) { show(out, esc(err.message), "error"); }
}

function pollJobs(out) {
  let tries = 0;
  const t = setInterval(async () => {
    tries += 1;
    try {
      const jobs = await api("/api/jobs?status=queued");
      const running = await api("/api/jobs?status=running");
      if (jobs.length + running.length === 0 || tries > 100) {
        clearInterval(t);
        if (tries <= 100) show(out, "Обработка завершена — обновите страницу или откройте материал.");
      }
    } catch { clearInterval(t); }
  }, 3000);
}

// ---------- item actions ----------
async function reprocessItem(id) {
  const out = document.getElementById("reprocess-result");
  try {
    await api(`/api/items/${id}/reprocess`, { method: "POST" });
    out.textContent = " Повторный анализ поставлен в очередь — обновите страницу через минуту.";
  } catch (err) { out.textContent = " Ошибка: " + err.message; }
}

// ---------- ideas ----------
async function generateIdeas() {
  const out = document.getElementById("generate-result");
  try {
    await api("/api/ideas/generate", { method: "POST" });
    show(out, "Генерация идей запущена в фоне (worker). Обновите страницу через 1–2 минуты.");
  } catch (err) { show(out, esc(err.message), "error"); }
}

async function rescoreIdea(id) {
  const out = document.getElementById("rescore-result");
  out.textContent = " Пересчёт…";
  try {
    await api(`/api/ideas/${id}/rescore`, { method: "POST" });
    location.reload();
  } catch (err) { out.textContent = " Ошибка: " + err.message; }
}

// ---------- reports ----------
async function generateReport() {
  const out = document.getElementById("report-result");
  out.innerHTML = '<div class="banner warn">Формируем отчёт…</div>';
  try {
    await api("/api/reports/generate", { method: "POST" });
    location.reload();
  } catch (err) { show(out, esc(err.message), "error"); }
}

// ---------- chat ----------
const chatForm = document.getElementById("chat-form");
if (chatForm) {
  let conversationId = null;
  const log = document.getElementById("chat-log");
  chatForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = document.getElementById("chat-input");
    const q = input.value.trim();
    if (!q) return;
    input.value = "";
    log.insertAdjacentHTML("beforeend", `<div class="chat-msg user">${esc(q)}</div>`);
    const waitEl = document.createElement("div");
    waitEl.className = "chat-msg assistant muted";
    waitEl.textContent = "Ищу по базе знаний…";
    log.appendChild(waitEl);
    log.scrollTop = log.scrollHeight;
    try {
      const data = await api("/api/chat", {
        method: "POST",
        body: JSON.stringify({ question: q, conversation_id: conversationId }),
      });
      conversationId = data.conversation_id;
      let cites = "";
      if (data.citations.length) {
        cites = '<div class="chat-cites">Источники:<br>' + data.citations.map(c =>
          `• <a href="/items/${c.item_id}">${esc(c.title)}</a> (${esc(c.kind)}` +
          (c.locator ? `, <span class="locator">${esc(c.locator)}</span>` : "") + ")").join("<br>") + "</div>";
      }
      waitEl.outerHTML = `<div class="chat-msg assistant">${esc(data.answer)}${cites}</div>`;
    } catch (err) {
      waitEl.outerHTML = `<div class="chat-msg assistant banner error">${esc(err.message)}</div>`;
    }
    log.scrollTop = log.scrollHeight;
  });
}

// ---------- settings ----------
const settingsForm = document.getElementById("settings-form");
if (settingsForm) {
  settingsForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const out = document.getElementById("settings-result");
    const csv = (id) => document.getElementById(id).value.split(",").map(s => s.trim()).filter(Boolean);
    try {
      await api("/api/settings", {
        method: "PUT",
        body: JSON.stringify({
          mode: document.getElementById("set-mode").value,
          interests: { topics: csv("set-interests") },
          skills: { list: csv("set-skills") },
          region: document.getElementById("set-region").value || null,
          budget_usd: parseFloat(document.getElementById("set-budget").value) || null,
          monthly_cost_limit_usd: parseFloat(document.getElementById("set-limit").value) || null,
        }),
      });
      out.textContent = " Сохранено ✓";
    } catch (err) { out.textContent = " Ошибка: " + err.message; }
  });
}
