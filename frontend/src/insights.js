// Words for the group insights panel (X1). Every number comes from the API
// (insights.py); these helpers only turn them into text. No money math.

/** 177 (tenths of a percent) -> "17.7%". Integer and string operations only. */
export function tipText(averageTip) {
  if (!averageTip) return "No tips yet";
  const t = averageTip.tenths_of_percent;
  return `${Math.floor(t / 10)}.${t % 10}%`;
}

export function plural(count, word) {
  return `${count} ${count === 1 ? word : `${word}s`}`;
}

/** "Sep 30" from an ISO timestamp. */
export function shortDate(iso) {
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/** The payments-saved tile: "None yet" rather than a bare 0, which read as a
 *  failure with one outing (phone polish 2). */
export function nettingValue(saved) {
  return saved === 0 ? "None yet" : String(saved);
}

/** "Each settle-up" is left out when it would only repeat the tile: one
 *  settle-up (the tile already gives its numbers). */
export function showEachSettleUp(settleUps) {
  return settleUps.length > 1;
}

/** One settle-up's saving: "11 → 4 payments, saved 7". */
export function savingText(s) {
  if (s.saved === 0) return `${plural(s.netted, "payment")}, nothing to net`;
  return `${s.separate} → ${plural(s.netted, "payment")}, saved ${s.saved}`;
}

/** Who an award goes to: names joined ("Lane and Morgan"), or the whole group
 *  for a group award (Netting Hero has no person winners). */
export function winnersText(winners) {
  const names = winners.map((w) => w.name);
  if (names.length === 0) return "The whole group";
  if (names.length === 1) return names[0];
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/** Awards need at least 2 outings (insights.py); say so instead of an empty grid. */
export function awardsNote(outingCount) {
  return outingCount < 2 ? "Awards appear after 2 outings." : null;
}
