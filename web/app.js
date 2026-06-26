"use strict";

const UNITS_HINT = "Disponible avec M2 (pilote constructeur)";

const state = {
  masters: [],
  edgeSubnet: "192.168.1.0/24",
  scanning: false,
};

const $ = (sel) => document.querySelector(sel);

async function api(path, opts) {
  const res = await fetch(path, opts);
  let body = null;
  try { body = await res.json(); } catch (_) { body = null; }
  return { ok: res.ok, status: res.status, body };
}

function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => { el.hidden = true; }, 2600);
}

function ipToInt(ip) {
  const p = ip.split(".");
  if (p.length !== 4) return null;
  let n = 0;
  for (const o of p) {
    if (!/^\d{1,3}$/.test(o)) return null;
    const v = Number(o);
    if (v < 0 || v > 255) return null;
    n = n * 256 + v;
  }
  return n >>> 0;
}

function inSubnet(ip, cidr) {
  const [net, bitsStr] = cidr.split("/");
  const bits = Number(bitsStr);
  const ipN = ipToInt(ip), netN = ipToInt(net);
  if (ipN === null || netN === null || !(bits >= 0 && bits <= 32)) return true;
  const mask = bits === 0 ? 0 : (0xffffffff << (32 - bits)) >>> 0;
  return (ipN & mask) === (netN & mask);
}

function conflictIps() {
  const counts = {};
  for (const m of state.masters) {
    if (m.ip) counts[m.ip] = (counts[m.ip] || 0) + 1;
  }
  return new Set(Object.keys(counts).filter((ip) => counts[ip] > 1));
}

function statusOf(m, conflicts) {
  if (!m.online) return "off";
  if (m.ip && conflicts.has(m.ip)) return "danger";
  return "ok";
}

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function renderMetrics() {
  const conflicts = conflictIps();
  const online = state.masters.filter((m) => m.online).length;
  const cards = [
    { label: "Maîtres", value: state.masters.length },
    { label: "En ligne", value: online },
    { label: "Conflits IP", value: conflicts.size, cls: conflicts.size ? "danger" : "" },
    { label: "Ports à nommer", value: "—", cls: "" },
  ];
  $("#metrics").innerHTML = cards.map((c) =>
    `<div class="metric"><div class="label">${c.label}</div>` +
    `<div class="value ${c.cls || ""}">${c.value}</div></div>`).join("");
}

function renderContent() {
  const content = $("#content");
  if (state.scanning) {
    content.innerHTML =
      `<div class="card"><div class="scanning"><div class="spinner"></div>` +
      `<div>Découverte DCP en cours…</div>` +
      `<div class="hint" style="margin-top:6px">Identify-All sur le segment</div></div></div>`;
    return;
  }
  if (state.masters.length === 0) {
    content.innerHTML =
      `<div class="card"><div class="empty"><div class="big">⦿</div>` +
      `<h2>Aucun maître dans l'inventaire</h2>` +
      `<p>Branchez les maîtres IO-Link sur le même segment réseau, puis lancez une découverte.</p>` +
      `<button class="btn-primary" onclick="runScan()">Lancer la découverte</button></div></div>`;
    return;
  }

  const conflicts = conflictIps();
  const groups = {};
  for (const m of state.masters) {
    const g = m.group || "Sans ligne";
    (groups[g] = groups[g] || []).push(m);
  }

  let rows = "";
  for (const g of Object.keys(groups).sort()) {
    rows += `<tr class="group-row"><td colspan="6">${esc(g)}</td></tr>`;
    for (const m of groups[g]) {
      const st = statusOf(m, conflicts);
      const isConf = m.ip && conflicts.has(m.ip);
      rows +=
        `<tr class="${isConf ? "row-conflict" : ""}">` +
        `<td><span class="dot ${st}"></span></td>` +
        `<td><div class="master-name">${esc(m.name || m.mac)}</div>` +
        `<div class="master-mac mono">${esc(m.mac)}</div></td>` +
        `<td>${esc(((m.brand || "") + " " + (m.model || "")).trim() || "—")}</td>` +
        `<td class="mono ${isConf ? "ip-conflict" : ""}">${esc(m.ip || "—")}${isConf ? " ⚠" : ""}</td>` +
        `<td>${m.port_count ? m.port_count : "—"}</td>` +
        `<td class="actions">` +
        `<button class="btn-ghost" title="Localiser" onclick="doBlink('${esc(m.mac)}')">Localiser</button>` +
        `<button class="btn-ghost" title="Configurer l'IP" onclick="openIpModal('${esc(m.mac)}')">Configurer l'IP</button>` +
        `<button class="btn-ghost" title="Gérer les ports" onclick="portsStub()">Gérer les ports</button>` +
        `</td></tr>`;
    }
  }
  $("#content").innerHTML =
    `<div class="card"><table><thead><tr>` +
    `<th></th><th>maître</th><th>modèle</th><th>ip</th><th>ports</th><th class="actions">actions</th>` +
    `</tr></thead><tbody>${rows}</tbody></table></div>`;
}

function render() { renderMetrics(); renderContent(); }

async function loadMasters() {
  const r = await api("/api/masters");
  state.masters = r.ok && Array.isArray(r.body) ? r.body : [];
  render();
}

async function runScan() {
  if (state.scanning) return;
  state.scanning = true;
  render();
  const r = await api("/api/scan", { method: "POST" });
  state.scanning = false;
  if (r.ok && r.body) {
    toast(`${r.body.masters} maître(s), ${r.body.others} autre(s) appareil(s)`);
  } else {
    toast("Échec de la découverte");
  }
  await loadMasters();
}

async function doBlink(mac) {
  const r = await api(`/api/masters/${encodeURIComponent(mac)}/blink`, { method: "POST" });
  toast(r.ok ? "Le maître clignote — repérez le boîtier" : "Échec du clignotement");
}

function portsStub() { toast(UNITS_HINT); }

function closeModal() { $("#modalRoot").innerHTML = ""; }

function openIpModal(mac) {
  const m = state.masters.find((x) => x.mac === mac);
  if (!m) return;
  const conflicts = conflictIps();
  const isConf = m.ip && conflicts.has(m.ip);

  $("#modalRoot").innerHTML =
    `<div class="modal-overlay" id="ovl">` +
    `<div class="modal"><div class="modal-accent"></div><div class="modal-body">` +
    `<div class="modal-head"><h3>Configurer l'adresse IP</h3>` +
    `<button class="btn-ghost" onclick="closeModal()">✕</button></div>` +
    `<div class="muted mono" style="font-size:12px;margin:4px 0 14px">${esc(m.name || m.mac)} · ${esc(m.mac)}</div>` +
    (isConf ? `<div class="conflict-banner">⚠ IP actuelle ${esc(m.ip)} — en conflit</div>` : "") +
    `<label>Adresse IP<input type="text" id="ipIn" value="${esc(m.ip || "")}" placeholder="192.168.1.20">` +
    `<span class="field-status" id="ipStatus"></span></label>` +
    `<div class="row2">` +
    `<label>Masque<input type="text" id="maskIn" value="${esc(m.netmask || "255.255.255.0")}"></label>` +
    `<label>Passerelle<input type="text" id="gwIn" value="${esc(m.gateway || "")}"></label>` +
    `</div>` +
    `<label class="check-row"><input type="checkbox" id="permIn" checked> Écrire de façon permanente (conservée au redémarrage)</label>` +
    `<div class="note">Le maître est adressé par sa MAC (DCP) — l'écriture fonctionne même en conflit d'IP. L'app revérifie ensuite la nouvelle adresse.</div>` +
    `<div class="modal-foot"><button onclick="closeModal()">Annuler</button>` +
    `<button class="btn-primary" id="applyBtn" onclick="applyIp('${esc(mac)}')">Appliquer</button></div>` +
    `</div></div></div>`;

  $("#ovl").addEventListener("click", (e) => { if (e.target.id === "ovl") closeModal(); });
  const ipIn = $("#ipIn");
  ipIn.addEventListener("input", () => validateIpField(mac));
  validateIpField(mac);
  ipIn.focus();
}

function validateIpField(mac) {
  const v = $("#ipIn").value.trim();
  const s = $("#ipStatus");
  const used = state.masters.filter((m) => m.mac !== mac && m.ip).map((m) => m.ip);
  if (ipToInt(v) === null) {
    s.className = "field-status danger"; s.textContent = "✕ format invalide"; return "invalid";
  }
  if (used.includes(v)) {
    s.className = "field-status danger"; s.textContent = "✕ déjà utilisée"; return "used";
  }
  if (!inSubnet(v, state.edgeSubnet)) {
    s.className = "field-status warn"; s.textContent = "⚠ hors du sous-réseau de l'edge"; return "out_of_subnet";
  }
  s.className = "field-status ok"; s.textContent = "✓ adresse libre"; return "free";
}

async function applyIp(mac) {
  const status = validateIpField(mac);
  if (status === "invalid" || status === "used") {
    toast(status === "used" ? "Adresse déjà utilisée" : "Format d'IP invalide");
    return;
  }
  const btn = $("#applyBtn");
  btn.disabled = true; btn.textContent = "Écriture (DCP)…";
  const r = await api(`/api/masters/${encodeURIComponent(mac)}/ip`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ip: $("#ipIn").value.trim(),
      netmask: $("#maskIn").value.trim() || "255.255.255.0",
      gateway: $("#gwIn").value.trim(),
      permanent: $("#permIn").checked,
    }),
  });
  if (r.ok) {
    closeModal();
    toast("Adresse IP mise à jour");
    await loadMasters();
  } else {
    const detail = (r.body && r.body.detail) || "échec";
    const fr = { used: "déjà utilisée", invalid: "format invalide",
                 verify_failed: "vérification après écriture échouée" }[detail] || detail;
    btn.disabled = false; btn.textContent = "Appliquer";
    toast("Erreur : " + fr);
  }
}

async function init() {
  const cfg = await api("/api/config");
  if (cfg.ok && cfg.body && cfg.body.edge_subnet) state.edgeSubnet = cfg.body.edge_subnet;
  $("#subtitle").textContent = "Segment usine · " + state.edgeSubnet;
  $("#scanBtn").addEventListener("click", runScan);
  await loadMasters();
}

window.runScan = runScan;
window.doBlink = doBlink;
window.openIpModal = openIpModal;
window.applyIp = applyIp;
window.closeModal = closeModal;
window.portsStub = portsStub;

init();
