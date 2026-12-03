// The client_key sent with Save outing (decision 59), so a double-click or a
// retried request saves one outing. crypto.randomUUID only exists in secure
// contexts (https, localhost); opened from a phone at http://192.168.x.x it
// is missing. crypto.getRandomValues works everywhere, so build the same kind
// of random (version 4) UUID from it (decision 72).

export function newKey(cryptoObj = globalThis.crypto) {
  if (typeof cryptoObj?.randomUUID === "function") return cryptoObj.randomUUID();
  const bytes = cryptoObj.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40; // version 4
  bytes[8] = (bytes[8] & 0x3f) | 0x80; // RFC 4122 variant
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}
