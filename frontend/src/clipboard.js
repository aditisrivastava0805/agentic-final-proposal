// S-C (decision 131): copy text for the group chat.
//
// navigator.clipboard only exists in a secure context (https or localhost).
// Over plain http on a LAN IP, as when a phone opens the laptop's app, it is
// missing, so the older way is tried: select a hidden textarea and run the
// "copy" command. If both fail, the caller shows the text to copy by hand.

/** true if the text reached the clipboard, false if it couldn't. */
export async function copyText(text, env = globalThis) {
  try {
    if (env.isSecureContext !== false && env.navigator?.clipboard?.writeText) {
      await env.navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Refused (no permission, page not focused): try the older way.
  }
  const doc = env.document;
  if (!doc?.body) return false;
  const area = doc.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.style.position = "fixed";
  area.style.top = "0";
  area.style.opacity = "0";
  doc.body.appendChild(area);
  try {
    area.select();
    return doc.execCommand?.("copy") === true;
  } catch {
    return false;
  } finally {
    area.remove();
  }
}
