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
