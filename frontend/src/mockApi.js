// In-memory mock backend for the GitHub Pages demo (no real hardware/backend).
// Mirrors the shape of api.js so the whole UI is clickable online.

const masters = [
  { mac: "00:02:01:00:00:AA", classification: "likely_master", brand: "ifm",
    model: "AL1320", driver: "ifm", ip: "192.168.1.11", netmask: "255.255.255.0",
    gateway: "", name: "Convoyeur entrée", port_count: 4, line: "",
    machine: "", online: true, last_seen: "", interface_role: "iot" },
  { mac: "00:0e:8c:00:00:BB", classification: "likely_master", brand: "Balluff",
    model: "BNI0006 (6-port)", driver: "balluff", ip: "192.168.1.12",
    netmask: "255.255.255.0", gateway: "", name: "Poste soudure", port_count: 6,
    line: "", machine: "", online: true, last_seen: "", interface_role: "fieldbus" },
  { mac: "00:02:01:00:00:CC", classification: "confirmed_master", brand: "ifm",
    model: "AL1350", driver: "ifm", ip: "192.168.1.13", netmask: "255.255.255.0",
    gateway: "", name: "Palettiseur", port_count: 8, line: "",
    machine: "", online: true, last_seen: "", interface_role: "single" },
  { mac: "00:07:46:00:00:DD", classification: "likely_master", brand: "Turck",
    model: "TBEN-L16", driver: "turck", ip: "192.168.1.14", netmask: "255.255.255.0",
    gateway: "", name: "Contrôle qualité", port_count: 16, line: "",
    machine: "", online: true, last_seen: "", interface_role: "single" },
];

const DEVICE_BY_PORT = { 1: "TA2105 température", 2: "PN7070 pression" };
const portsState = {};  // mac -> { portNum: {name, unit, mode, name_written} }
const iodds = [];       // in-memory store for the demo IODD manager
let processDataTick = 0; // makes the process-data poll visibly change each call

const ok = (body) => ({ ok: true, status: 200, body });
const err = (status, detail) => ({ ok: false, status, body: { detail } });
const find = (mac) => masters.find((m) => m.mac === mac);

export const mockApi = {
  config: async () => ok({ edge_subnet: "192.168.1.0/24" }),

  scan: async () => ok({ masters: masters.length, others: 1 }),

  masters: async () => ok(masters.map((m) => ({ kind: "iolink_master", ...m }))),

  refreshMasters: async () => ok(masters.map((m) => ({ kind: "iolink_master", ...m }))),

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
    if (m.interface_role === "fieldbus") {
      return ok({ driver: m.driver, capabilities: {}, configurable: false,
        reason: "no_selfdescribing_interface", ports: [] });
    }
    const st = portsState[mac] || {};

    if (m.kind === "remote_io") {
      const ports = [];
      for (let phys = 1; phys <= (m.port_count || 8); phys++) {
        for (const pin of ["pin4", "pin2"]) {
          const ch = (phys - 1) * 2 + (pin === "pin4" ? 1 : 2);
          const s = st[ch] || {};
          ports.push({
            master_mac: mac, port: ch, phys_port: phys, pin,
            value: s.value || (ch === 1 ? "High" : "Low"),
            invert: s.invert ?? false, debounce_ms: s.debounce_ms ?? 0,
            hold_time_ms: s.hold_time_ms ?? 0, hold_level: s.hold_level || "low",
            name: s.name || "", name_written: !!s.name_written, connected_device: "",
          });
        }
      }
      return ok({
        driver: m.driver,
        capabilities: { kind: "remote_io", can_write_name: true, can_write_invert: true,
          can_write_debounce: true, can_write_hold: true },
        configurable: true,
        ports,
      });
    }

    const ports = [];
    for (let i = 1; i <= (m.port_count || 8); i++) {
      const dev = DEVICE_BY_PORT[i] || "";
      const s = st[i] || {};
      ports.push({
        master_mac: mac, port: i, connected_device: dev,
        mode: s.mode || (dev ? "IO-Link" : "Disabled"),
        pin2: s.pin2 || "DI",
        name: s.name || "", unit: s.unit || "",
        name_written: !!s.name_written, unit_written: false,
      });
    }
    return ok({
      driver: m.driver,
      capabilities: { can_write_name: true, can_write_unit: false, can_write_mode: true },
      configurable: true,
      ports,
    });
  },

  setPort: async (mac, port, body) => {
    const st = portsState[mac] || (portsState[mac] = {});
    if (body.settings) {
      st[port] = { ...(st[port] || {}), name: body.name, ...body.settings, name_written: true };
      return ok({ ok: true, kind: "remote_io" });
    }
    st[port] = { name: body.name, unit: body.unit, mode: body.mode, pin2: body.pin2, name_written: true };
    return ok({ ok: true, unit_written: false, mode_written: !!body.mode });
  },

  setName: async (mac, body) => {
    const m = find(mac);
    if (!m) return err(404, "not_found");
    m.name = (body.name || "").trim();
    return ok({ ok: true });
  },

  setPortCount: async (mac, body) => {
    const m = find(mac);
    if (!m) return err(404, "not_found");
    const n = Number(body.port_count);
    if (![4, 6, 8, 12, 16].includes(n)) return err(422, "invalid");
    m.port_count = n;
    return ok({ ok: true });
  },

  // The demo drivers have no acyclic channel — the identity column and expert
  // ISDU panel simply stay hidden, same as a real remote-IO module would.
  identity: async () => ok([]),
  refreshIdentity: async () => err(501, "isdu_unsupported"),
  confirmIdentity: async () => err(404, "not_found"),
  readIsdu: async () => err(501, "isdu_unsupported"),
  writeIsdu: async () => err(501, "isdu_unsupported"),

  // Demo IODD store: an in-memory list plus one canned parameter set (PN7070)
  // returned once at least one IODD has been "uploaded", so the demo build can
  // show the whole upload -> read -> edit -> save flow without real hardware.
  params: async (mac, port) => {
    if (iodds.length === 0) return err(409, "no_iodd");
    return ok({
      provider: "local", role: "maintenance", roles: ["maintenance", "specialist"],
      product_name: "PN7070", units_loaded: true,
      menus: [{
        name: "Paramètres", submenus: [], params: [
          { key: "61:1", name: "SP1", description: "Point de commutation", access: "rw",
            value: 30.0, unit: "1137", unit_symbol: "bar", minimum: 0, maximum: 100,
            values: {}, kind: "UIntegerT", error: "" },
          { key: "61:2", name: "rP1", description: "Point de repos", access: "rw",
            value: 28.0, unit: "1137", unit_symbol: "bar", minimum: 0, maximum: 100,
            values: {}, kind: "UIntegerT", error: "" },
          { key: "60:0", name: "Logique de sortie", description: "", access: "rw",
            value: 1, unit: "", unit_symbol: "", minimum: null, maximum: null,
            values: { 0: "NPN", 1: "PNP" }, kind: "UIntegerT", error: "" },
          { key: "62:0", name: "Numéro de série", description: "", access: "ro",
            value: "ABC123", unit: "", unit_symbol: "", minimum: null, maximum: null,
            values: {}, kind: "StringT", error: "" },
        ],
      }],
    });
  },
  writeParams: async (mac, port, body) => {
    const changes = body.changes || {};
    return ok(Object.keys(changes).map((key) => ({
      key, name: key, verdict: "written", value: changes[key], detail: "",
    })));
  },

  // A flat value would make the 1s poll invisible in the demo — nudge the
  // pressure reading and flip the switching state on every call.
  processData: async () => {
    if (iodds.length === 0) return err(409, "no_iodd");
    processDataTick += 1;
    const pressure = 39.1 + (processDataTick % 5) * 0.1;
    return ok({
      role: "maintenance", units_loaded: true, read_at: new Date().toISOString(),
      values: [
        { key: "pd:1", name: "Pression", value: Number(pressure.toFixed(2)), unit: "1137",
          unit_symbol: "bar", kind: "IntegerT", source: "pdin", display_format: "Dec.2",
          values: {}, error: "" },
        { key: "pd:2", name: "Etat de commutation [OUT2]", value: processDataTick % 2 === 0,
          kind: "BooleanT", values: { false: "inactif", true: "actif" },
          display_format: "", error: "" },
      ],
    });
  },

  ioddList: async () => ok(iodds),
  ioddUpload: async () => {
    const entry = { vendor_id: 310, device_id: 399, product_name: "PN7070",
      iodd_version: "V1.04", uploaded_at: new Date().toISOString() };
    iodds.push(entry);
    return ok(entry);
  },
  ioddDelete: async (vendorId, deviceId) => {
    const i = iodds.findIndex((d) => d.vendor_id === vendorId && d.device_id === deviceId);
    if (i === -1) return err(404, "not_found");
    iodds.splice(i, 1);
    return ok({ ok: true });
  },

  // The demo has no SIGMA to pair with, and api.js swaps this object in whole
  // for the VITE_MOCK build — so these must exist or App's mount-time
  // setupStatus() call is undefined and the demo dies on load. Reported as
  // already configured so visitors land on the app, not the Setup screen.
  setupStatus: async () => ok({ configured: true, baseUrl: "https://sigma.demo",
                                site: "Usine de démonstration", username: "demo" }),
  setupManual: async () => ok({ configured: true, baseUrl: "https://sigma.demo",
                                site: "Usine de démonstration", username: "demo" }),
  setupPair: async () => ok({ configured: true, baseUrl: "https://sigma.demo",
                              site: "Usine de démonstration", username: "demo" }),

  addMasterByIp: async (ip) => {
    if (masters.some((m) => m.ip === ip)) return err(422, "duplicate");
    const m = {
      mac: `00:11:22:00:00:${(masters.length + 1).toString(16).padStart(2, "0").toUpperCase()}`,
      classification: "other_device", kind: "remote_io", brand: "ifm", model: "AL4042",
      driver: "ifm_io", ip, netmask: "255.255.255.0", gateway: "",
      name: `remote-io-${masters.length + 1}`,
      port_count: 8, line: "", machine: "", online: true, last_seen: "", interface_role: "single",
    };
    masters.push(m);
    return ok(m);
  },
};
