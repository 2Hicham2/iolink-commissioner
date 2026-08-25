export function ipToInt(ip) {
  const p = String(ip).split(".");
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

export function inSubnet(ip, cidr) {
  const [net, bitsStr] = String(cidr).split("/");
  const bits = Number(bitsStr);
  const ipN = ipToInt(ip), netN = ipToInt(net);
  if (ipN === null || netN === null || !(bits >= 0 && bits <= 32)) return true;
  const mask = bits === 0 ? 0 : (0xffffffff << (32 - bits)) >>> 0;
  return (ipN & mask) === (netN & mask);
}

export function conflictIps(masters) {
  const counts = {};
  for (const m of masters) if (m.ip) counts[m.ip] = (counts[m.ip] || 0) + 1;
  return new Set(Object.keys(counts).filter((ip) => counts[ip] > 1));
}

export function statusOf(m, conflicts) {
  if (!m.online) return "off";
  if (m.ip && conflicts.has(m.ip)) return "danger";
  return "ok";
}

export function isValidIp(s) {
  return ipToInt(s) !== null;
}

// A multiprotocol master exposes two interfaces (fieldbus + IoT) as two MAC
// entries in the same vendor MAC block (first 5 octets shared). Hide an
// OFFLINE interface only when a sibling interface of the same physical
// device is online — so a fully offline master still shows one row instead
// of vanishing from the inventory.
function macBlock(mac) {
  return String(mac || "").toLowerCase().split(":").slice(0, 5).join(":");
}

export function visibleMasters(masters) {
  const onlineBlocks = new Set(
    masters.filter((m) => m.online).map((m) => macBlock(m.mac)));
  return masters.filter((m) => m.online || !onlineBlocks.has(macBlock(m.mac)));
}
