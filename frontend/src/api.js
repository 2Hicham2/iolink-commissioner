async function j(path, opts) {
  const res = await fetch(path, opts);
  let body = null;
  try { body = await res.json(); } catch (_) { body = null; }
  return { ok: res.ok, status: res.status, body };
}

const post = (p, b) => j(p, b ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) } : { method: "POST" });

export const api = {
  config: () => j("/api/config"),
  scan: () => post("/api/scan"),
  masters: () => j("/api/masters"),
  setIp: (mac, body) => post(`/api/masters/${encodeURIComponent(mac)}/ip`, body),
  blink: (mac) => post(`/api/masters/${encodeURIComponent(mac)}/blink`),
  ports: (mac) => j(`/api/masters/${encodeURIComponent(mac)}/ports`),
  setPort: (mac, port, body) => post(`/api/masters/${encodeURIComponent(mac)}/ports/${port}`, body),
  setLocation: (mac, body) => post(`/api/masters/${encodeURIComponent(mac)}/location`, body),
  locations: () => j("/api/locations"),
};
