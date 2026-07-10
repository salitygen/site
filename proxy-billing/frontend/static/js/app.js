const state = {
  token: localStorage.getItem("pb_token") || "",
  users: [],
  proxies: [],
  editing: null,
  configUser: null,
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => [...document.querySelectorAll(sel)];

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  if (options.body && !(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(options.body);
  }
  const res = await fetch(`/api${path}`, { ...options, headers });
  if (res.status === 401) {
    logout();
    throw new Error("Требуется авторизация");
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || res.statusText || "Ошибка запроса");
  return data;
}

function fmtBytes(n) {
  const u = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  let v = Number(n) || 0;
  while (v >= 1024 && i < u.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(i ? 1 : 0)} ${u[i]}`;
}

function fmtRate(kbps) {
  if (!kbps) return "∞";
  if (kbps >= 1000) return `${(kbps / 1000).toFixed(kbps % 1000 ? 1 : 0)} Mbps`;
  return `${kbps} kbps`;
}

function showApp(loggedIn) {
  $("#login-view").hidden = loggedIn;
  $("#app-view").hidden = !loggedIn;
}

function logout() {
  state.token = "";
  localStorage.removeItem("pb_token");
  showApp(false);
}

function switchTab(name) {
  $$(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".tab").forEach((t) => t.classList.toggle("active", t.id === `tab-${name}`));
  if (name === "dashboard") loadDashboard();
  if (name === "users") loadUsers();
  if (name === "proxies") loadProxies();
  if (name === "system") loadSystem();
}

async function loadDashboard() {
  const d = await api("/dashboard");
  $("#stats").innerHTML = [
    ["Пользователи", `${d.users_enabled} / ${d.users_total}`],
    ["Прокси", `${d.proxies_enabled} / ${d.proxies_total}`],
    ["Здоровые прокси", d.proxies_healthy],
    ["Активные соединения", d.active_connections],
    ["Трафик пользователей", fmtBytes(d.traffic_total_bytes)],
  ]
    .map(
      ([label, value], i) =>
        `<div class="stat" style="animation-delay:${i * 40}ms"><div class="label">${label}</div><div class="value">${value}</div></div>`
    )
    .join("");
}

async function loadUsers() {
  state.users = await api("/users");
  const tb = $("#users-tbody");
  tb.innerHTML = state.users
    .map(
      (u) => `<tr>
      <td>${u.id}</td>
      <td><strong>${escapeHtml(u.username)}</strong>${u.display_name ? `<div class="muted">${escapeHtml(u.display_name)}</div>` : ""}</td>
      <td class="mono">${u.vpn_ip}</td>
      <td class="mono">${fmtRate(u.rate_down_kbps)} / ${fmtRate(u.rate_up_kbps)}</td>
      <td class="mono">${fmtBytes(u.traffic_used_bytes)}${u.traffic_quota_bytes ? ` / ${fmtBytes(u.traffic_quota_bytes)}` : ""}</td>
      <td><span class="badge ${u.enabled ? "on" : "off"}">${u.enabled ? "вкл" : "выкл"}</span></td>
      <td class="actions">
        <button data-act="config" data-id="${u.id}">Конфиг</button>
        <button data-act="edit" data-id="${u.id}">Изменить</button>
        <button class="danger" data-act="del" data-id="${u.id}">Удалить</button>
      </td>
    </tr>`
    )
    .join("");
}

async function loadProxies() {
  state.proxies = await api("/proxies");
  const tb = $("#proxies-tbody");
  tb.innerHTML = state.proxies
    .map((p) => {
      const status = !p.enabled ? "off" : p.healthy ? "on" : "bad";
      const statusText = !p.enabled ? "выкл" : p.healthy ? "ok" : "ошибка";
      return `<tr>
      <td>${p.id}</td>
      <td><strong>${escapeHtml(p.name)}</strong></td>
      <td class="mono">${escapeHtml(p.host)}:${p.port}</td>
      <td>${p.proxy_type}</td>
      <td>${p.weight}</td>
      <td class="mono">${p.active_connections}${p.max_connections ? ` / ${p.max_connections}` : ""}</td>
      <td><span class="badge ${status}" title="${escapeHtml(p.last_error || "")}">${statusText}</span></td>
      <td class="actions">
        <button data-act="edit" data-id="${p.id}">Изменить</button>
        <button class="danger" data-act="del" data-id="${p.id}">Удалить</button>
      </td>
    </tr>`;
    })
    .join("");
}

async function loadSystem() {
  const s = await api("/system/status");
  $("#system-status").textContent = JSON.stringify(s, null, 2);
}

function escapeHtml(s) {
  return String(s ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function openModal({ title, fieldsHtml, onSubmit }) {
  $("#modal-title").textContent = title;
  $("#modal-fields").innerHTML = fieldsHtml;
  $("#modal-error").hidden = true;
  const modal = $("#modal");
  const form = $("#modal-form");
  form.onsubmit = async (e) => {
    e.preventDefault();
    try {
      await onSubmit(new FormData(form));
      modal.close();
    } catch (err) {
      const el = $("#modal-error");
      el.hidden = false;
      el.textContent = err.message;
    }
  };
  modal.showModal();
}

function userForm(u = null) {
  const isEdit = !!u;
  openModal({
    title: isEdit ? `Пользователь ${u.username}` : "Новый пользователь",
    fieldsHtml: `
      ${isEdit ? "" : `<label>Логин<input name="username" required pattern="[a-zA-Z0-9_\\-\\.]+" /></label>`}
      <label>Отображаемое имя<input name="display_name" value="${escapeHtml(u?.display_name || "")}" /></label>
      <label>Email<input name="email" type="email" value="${escapeHtml(u?.email || "")}" /></label>
      <div class="grid-2">
        <label>Скорость вниз, kbps<input name="rate_down_kbps" type="number" min="0" value="${u?.rate_down_kbps ?? 0}" /></label>
        <label>Скорость вверх, kbps<input name="rate_up_kbps" type="number" min="0" value="${u?.rate_up_kbps ?? 0}" /></label>
      </div>
      <div class="grid-2">
        <label>Burst, kbps<input name="burst_kbps" type="number" min="0" value="${u?.burst_kbps ?? 0}" /></label>
        <label>Квота, байт<input name="traffic_quota_bytes" type="number" min="0" value="${u?.traffic_quota_bytes ?? 0}" /></label>
      </div>
      <label>Баланс (копейки)<input name="balance" type="number" value="${u?.balance ?? 0}" /></label>
      <label>Заметки<textarea name="notes" rows="2">${escapeHtml(u?.notes || "")}</textarea></label>
      <label><input name="enabled" type="checkbox" ${u?.enabled !== false ? "checked" : ""} /> Включён</label>
      ${isEdit ? `<label><input name="reset_traffic" type="checkbox" /> Сбросить счётчик трафика</label>` : ""}
      <p class="muted">0 kbps / 0 байт = без ограничений</p>
    `,
    onSubmit: async (fd) => {
      const body = {
        display_name: fd.get("display_name") || null,
        email: fd.get("email") || null,
        notes: fd.get("notes") || null,
        rate_down_kbps: Number(fd.get("rate_down_kbps") || 0),
        rate_up_kbps: Number(fd.get("rate_up_kbps") || 0),
        burst_kbps: Number(fd.get("burst_kbps") || 0),
        traffic_quota_bytes: Number(fd.get("traffic_quota_bytes") || 0),
        balance: Number(fd.get("balance") || 0),
        enabled: fd.get("enabled") === "on",
      };
      if (isEdit) {
        body.reset_traffic = fd.get("reset_traffic") === "on";
        await api(`/users/${u.id}`, { method: "PATCH", body });
      } else {
        body.username = String(fd.get("username"));
        await api("/users", { method: "POST", body });
      }
      await loadUsers();
      await loadDashboard();
    },
  });
}

function proxyForm(p = null) {
  const isEdit = !!p;
  openModal({
    title: isEdit ? `Прокси ${p.name}` : "Новый прокси",
    fieldsHtml: `
      <label>Название<input name="name" required value="${escapeHtml(p?.name || "")}" /></label>
      <div class="grid-2">
        <label>IP / хост<input name="host" required value="${escapeHtml(p?.host || "")}" /></label>
        <label>Порт<input name="port" type="number" min="1" max="65535" required value="${p?.port || 1080}" /></label>
      </div>
      <div class="grid-2">
        <label>Логин<input name="username" value="${escapeHtml(p?.username || "")}" /></label>
        <label>Пароль<input name="password" type="password" value="${escapeHtml(p?.password || "")}" placeholder="${isEdit ? "оставьте пустым чтобы не менять" : ""}" /></label>
      </div>
      <div class="grid-2">
        <label>Тип
          <select name="proxy_type">
            <option value="socks5" ${p?.proxy_type !== "http" ? "selected" : ""}>SOCKS5</option>
            <option value="http" ${p?.proxy_type === "http" ? "selected" : ""}>HTTP</option>
          </select>
        </label>
        <label>Вес<input name="weight" type="number" min="1" value="${p?.weight ?? 100}" /></label>
      </div>
      <label>Макс. соединений (0 = ∞)<input name="max_connections" type="number" min="0" value="${p?.max_connections ?? 0}" /></label>
      <label>Заметки<textarea name="notes" rows="2">${escapeHtml(p?.notes || "")}</textarea></label>
      <label><input name="enabled" type="checkbox" ${p?.enabled !== false ? "checked" : ""} /> Включён</label>
    `,
    onSubmit: async (fd) => {
      const body = {
        name: String(fd.get("name")),
        host: String(fd.get("host")),
        port: Number(fd.get("port")),
        username: fd.get("username") || null,
        proxy_type: String(fd.get("proxy_type")),
        weight: Number(fd.get("weight") || 100),
        max_connections: Number(fd.get("max_connections") || 0),
        notes: fd.get("notes") || null,
        enabled: fd.get("enabled") === "on",
      };
      const pwd = String(fd.get("password") || "");
      if (!isEdit || pwd) body.password = pwd || null;
      if (isEdit) {
        if (!pwd) delete body.password;
        await api(`/proxies/${p.id}`, { method: "PATCH", body });
      } else {
        await api("/proxies", { method: "POST", body });
      }
      await loadProxies();
      await loadDashboard();
    },
  });
}

async function showConfig(userId) {
  const data = await api(`/users/${userId}/config`);
  state.configUser = data;
  $("#config-text").textContent = data.config;
  $("#config-modal").showModal();
}

function bindEvents() {
  $("#login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const err = $("#login-error");
    err.hidden = true;
    try {
      const data = await api("/auth/login", {
        method: "POST",
        body: { username: fd.get("username"), password: fd.get("password") },
      });
      state.token = data.access_token;
      localStorage.setItem("pb_token", state.token);
      showApp(true);
      switchTab("dashboard");
    } catch (ex) {
      err.hidden = false;
      err.textContent = ex.message;
    }
  });

  $("#logout-btn").addEventListener("click", logout);
  $$(".nav-btn").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  $("#btn-add-user").addEventListener("click", () => userForm());
  $("#btn-add-proxy").addEventListener("click", () => proxyForm());
  $("#modal-cancel").addEventListener("click", () => $("#modal").close());

  $("#users-tbody").addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-act]");
    if (!btn) return;
    const id = Number(btn.dataset.id);
    const u = state.users.find((x) => x.id === id);
    if (btn.dataset.act === "edit") userForm(u);
    if (btn.dataset.act === "config") showConfig(id);
    if (btn.dataset.act === "del" && confirm(`Удалить пользователя ${u.username}?`)) {
      await api(`/users/${id}`, { method: "DELETE" });
      await loadUsers();
    }
  });

  $("#proxies-tbody").addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-act]");
    if (!btn) return;
    const id = Number(btn.dataset.id);
    const p = state.proxies.find((x) => x.id === id);
    if (btn.dataset.act === "edit") proxyForm(p);
    if (btn.dataset.act === "del" && confirm(`Удалить прокси ${p.name}?`)) {
      await api(`/proxies/${id}`, { method: "DELETE" });
      await loadProxies();
    }
  });

  $("#btn-sync").addEventListener("click", async () => {
    await api("/system/sync", { method: "POST" });
    await loadSystem();
  });

  $("#config-close").addEventListener("click", () => $("#config-modal").close());
  $("#config-copy").addEventListener("click", async () => {
    await navigator.clipboard.writeText($("#config-text").textContent);
  });
  $("#config-download").addEventListener("click", () => {
    const blob = new Blob([$("#config-text").textContent], { type: "text/plain" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${state.configUser?.username || "client"}.conf`;
    a.click();
  });
}

async function boot() {
  bindEvents();
  if (!state.token) {
    showApp(false);
    return;
  }
  try {
    await api("/dashboard");
    showApp(true);
    switchTab("dashboard");
  } catch {
    logout();
  }
}

boot();
