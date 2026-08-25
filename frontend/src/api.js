import { mockApi } from "./mockApi.js";

async function j(path, opts) {
  const res = await fetch(path, opts);
  let body = null;
  try { body = await res.json(); } catch (_) { body = null; }
  return { ok: res.ok, status: res.status, body };
}

const post = (p, b) => j(p, b ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) } : { method: "POST" });
const put = (p, b) => j(p, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) });
const del = (p) => j(p, { method: "DELETE" });

const realApi = {
  config: () => j("/api/config"),
  scan: () => post("/api/scan"),
  masters: () => j("/api/masters"),
  refreshMasters: () => post("/api/masters/refresh"),
  setIp: (mac, body) => post(`/api/masters/${encodeURIComponent(mac)}/ip`, body),
  blink: (mac) => post(`/api/masters/${encodeURIComponent(mac)}/blink`),
  reboot: (mac) => post(`/api/masters/${encodeURIComponent(mac)}/reboot`),
  ports: (mac) => j(`/api/masters/${encodeURIComponent(mac)}/ports`),
  setPort: (mac, port, body) => post(`/api/masters/${encodeURIComponent(mac)}/ports/${port}`, body),
  setName: (mac, body) => post(`/api/masters/${encodeURIComponent(mac)}/name`, body),
  setPortCount: (mac, body) => post(`/api/masters/${encodeURIComponent(mac)}/port-count`, body),
  addMasterByIp: (ip) => post("/api/masters/add", { ip }),
  identity: (mac) => j(`/api/masters/${encodeURIComponent(mac)}/identity`),
  refreshIdentity: (mac) => post(`/api/masters/${encodeURIComponent(mac)}/identity/refresh`),
  confirmIdentity: (mac, port) => post(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/identity/confirm`),
  readIsdu: (mac, port, body) => post(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/isdu`, body),
  writeIsdu: (mac, port, body) => put(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/isdu`, body),

  params: (mac, port, role) => j(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/params${role ? `?role=${encodeURIComponent(role)}` : ""}`),
  writeParams: (mac, port, changes) => put(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/params`, { changes }),

  processData: (mac, port, role) => j(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/process-data${role ? `?role=${encodeURIComponent(role)}` : ""}`),

  sigmaMachines: () => j("/api/sigma/machines"),
  getSignal: (mac, port) => j(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/signal`),
  saveSignalDraft: (mac, port, body) => post(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/signal`, body),
  publishSignal: (mac, port) => post(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/signal/publish`),
  setMultiplier: (mac, port, multiplier) => post(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/signal/multiplier`, { multiplier }),

  getAlarm: (mac, port) => j(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/alarm`),
  saveAlarm: (mac, port, body) => post(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/alarm`, body),
  deleteAlarm: (mac, port) => del(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/alarm`),

  getEventAlarm: (mac, port) => j(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/event-alarm`),
  saveEventAlarm: (mac, port, body) => post(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/event-alarm`, body),
  deleteEventAlarm: (mac, port) => del(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/event-alarm`),
  eventCatalogue: (mac, port) => j(`/api/masters/${encodeURIComponent(mac)}/ports/${port}/events`),

  setupStatus: () => j("/api/setup/status"),
  setupManual: (body) => post("/api/setup/manual", body),
  setupPair: (body) => post("/api/setup/pair", body),

  ioddList: () => j("/api/iodd"),
  ioddUpload: (file) => j("/api/iodd", { method: "POST", body: file }),
  ioddDelete: (vendorId, deviceId) => j(`/api/iodd/${vendorId}/${deviceId}`, { method: "DELETE" }),
};

// Built with VITE_MOCK=1 (the GitHub Pages demo) -> use the in-memory mock backend.
export const api = import.meta.env.VITE_MOCK === "1" ? mockApi : realApi;
