// Group remote-IO DI channels by physical M12 socket.
// Each socket carries two channels: pin 4 (left) and pin 2 (right).
// Falls back to pairing by channel number when phys_port is missing
// (ch1/ch2 -> P1, ch3/ch4 -> P2, ...).
export function groupChannels(ports) {
  const sockets = new Map();
  for (const ch of ports) {
    const phys = ch.phys_port ?? Math.ceil(ch.port / 2);
    const pin = ch.pin === "pin4" || (!ch.pin && ch.port % 2 === 1) ? "pin4" : "pin2";
    if (!sockets.has(phys)) sockets.set(phys, { phys, pin4: null, pin2: null });
    sockets.get(phys)[pin] = ch;
  }
  return [...sockets.values()].sort((a, b) => a.phys - b.phys);
}
