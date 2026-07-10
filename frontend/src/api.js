import { mockApi } from "./mockApi.js";

async function j(path, opts) {
  const res = await fetch(path, opts);
  let body = null;
  try { body = await res.json(); } catch (_) { body = null; }
  return { ok: res.ok, status: res.status, body };
}

const post = (p, b) => j(p, b ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) } : { method: "POST" });

const realApi = {
  config: () => j("/api/config"),
  scan: () => post("/api/scan"),
  masters: () => j("/api/masters"),
  refreshMasters: () => post("/api/masters/refresh"),
  setIp: (mac, body) => post(`/api/masters/${encodeURIComponent(mac)}/ip`, body),
  blink: (mac) => post(`/api/masters/${encodeURIComponent(mac)}/blink`),
  ports: (mac) => j(`/api/masters/${encodeURIComponent(mac)}/ports`),
  setPort: (mac, port, body) => post(`/api/masters/${encodeURIComponent(mac)}/ports/${port}`, body),
  setName: (mac, body) => post(`/api/masters/${encodeURIComponent(mac)}/name`, body),
  setPortCount: (mac, body) => post(`/api/masters/${encodeURIComponent(mac)}/port-count`, body),
  addMasterByIp: (ip) => post("/api/masters/add", { ip }),
};

// Built with VITE_MOCK=1 (the GitHub Pages demo) -> use the in-memory mock backend.
export const api = import.meta.env.VITE_MOCK === "1" ? mockApi : realApi;
