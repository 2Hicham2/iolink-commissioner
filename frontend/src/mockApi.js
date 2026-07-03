// In-memory mock backend for the GitHub Pages demo (no real hardware/backend).
// Mirrors the shape of api.js so the whole UI is clickable online.

const masters = [
  { mac: "00:02:01:00:00:AA", classification: "likely_master", brand: "ifm",
    model: "AL1320", driver: "ifm", ip: "192.168.1.11", netmask: "255.255.255.0",
    gateway: "", name: "master-lig01-01", port_count: 4, line: "LIG-01",
    machine: "", online: true, last_seen: "" },
  { mac: "00:0e:8c:00:00:BB", classification: "likely_master", brand: "Balluff",
    model: "BNI0006 (6-port)", driver: "balluff", ip: "192.168.1.12",
    netmask: "255.255.255.0", gateway: "", name: "master-lig01-02", port_count: 6,
    line: "LIG-01", machine: "", online: true, last_seen: "" },
  { mac: "00:02:01:00:00:CC", classification: "confirmed_master", brand: "ifm",
    model: "AL1350", driver: "ifm", ip: "192.168.1.13", netmask: "255.255.255.0",
    gateway: "", name: "master-lig02-01", port_count: 8, line: "LIG-02",
    machine: "", online: true, last_seen: "" },
  { mac: "00:07:46:00:00:DD", classification: "likely_master", brand: "Turck",
    model: "TBEN-L16", driver: "turck", ip: "192.168.1.14", netmask: "255.255.255.0",
    gateway: "", name: "master-lig02-02", port_count: 16, line: "",
    machine: "", online: true, last_seen: "" },
];

const DEVICE_BY_PORT = { 1: "TA2105 température", 2: "PN7070 pression" };
const portsState = {};  // mac -> { portNum: {name, unit, mode, name_written} }

const ok = (body) => ({ ok: true, status: 200, body });
const err = (status, detail) => ({ ok: false, status, body: { detail } });
const find = (mac) => masters.find((m) => m.mac === mac);

export const mockApi = {
  config: async () => ok({ edge_subnet: "192.168.1.0/24" }),

  scan: async () => ok({ masters: masters.length, others: 1 }),

  masters: async () => ok(masters.map((m) => ({ ...m }))),

  setIp: async (mac, body) => {
    const m = find(mac);
    if (!m) return err(404, "not_found");
    if (masters.some((x) => x.mac !== mac && x.ip === body.ip)) return err(409, "used");
    m.ip = body.ip;
    if (body.netmask) m.netmask = body.netmask;
    m.gateway = body.gateway || "";
    return ok({ ok: true });
  },

  blink: async () => ok({ ok: true }),

  ports: async (mac) => {
    const m = find(mac);
    if (!m) return err(404, "not_found");
    if (!m.ip) return err(409, "no_ip");
    const st = portsState[mac] || {};
    const ports = [];
    for (let i = 1; i <= (m.port_count || 8); i++) {
      const dev = DEVICE_BY_PORT[i] || "";
      const s = st[i] || {};
      ports.push({
        master_mac: mac, port: i, connected_device: dev,
        mode: s.mode || (dev ? "IO-Link" : "Disabled"),
        name: s.name || "", unit: s.unit || "",
        name_written: !!s.name_written, unit_written: false,
      });
    }
    return ok({
      driver: m.driver,
      capabilities: { can_write_name: true, can_write_unit: false, can_write_mode: true },
      ports,
    });
  },

  setPort: async (mac, port, body) => {
    const st = portsState[mac] || (portsState[mac] = {});
    st[port] = { name: body.name, unit: body.unit, mode: body.mode, name_written: true };
    return ok({ ok: true, unit_written: false, mode_written: !!body.mode });
  },

  locations: async () => {
    const lines = [...new Set(masters.map((m) => m.line).filter(Boolean))].sort();
    return ok({ lines, machines: [] });
  },

  setLocation: async (mac, body) => {
    const m = find(mac);
    if (!m) return err(404, "not_found");
    m.line = body.line || "";
    return ok({ ok: true });
  },

  addMasterByIp: async (ip) => {
    if (masters.some((m) => m.ip === ip)) return err(422, "duplicate");
    const m = {
      mac: `00:11:22:00:00:${(masters.length + 1).toString(16).padStart(2, "0").toUpperCase()}`,
      classification: "remote_io", brand: "ifm", model: "AL4042", driver: "ifm_io",
      ip, netmask: "255.255.255.0", gateway: "", name: `remote-io-${masters.length + 1}`,
      port_count: 4, line: "", machine: "", online: true, last_seen: "",
    };
    masters.push(m);
    return ok(m);
  },
};
