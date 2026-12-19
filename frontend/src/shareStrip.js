// The share strip above Back/Next on step 4 (phone polish 2, decision 142).
// Pure helpers: which letters each small avatar shows, and how many people fit
// in the strip's two rows. No money: the shares come from the preview API.

/**
 * Letters for each member's avatar in the strip, by id. One letter, unless
 * another member shares that initial: then the initial plus the member's
 * letter at the first position where they differ from every other member with
 * that initial (Blair "Bl" / Bob "Bo", Cam "Cm" / Casey "Cs"). Case is ignored.
 * With no such position (one name starts another: "Al" / "Alex"), the first
 * two letters.
 */
export function stripLabels(members) {
  const name = (m) => m.name.trim();
  const byInitial = new Map();
  for (const m of members) {
    const key = name(m).slice(0, 1).toLowerCase();
    byInitial.set(key, [...(byInitial.get(key) ?? []), m]);
  }
  const labels = {};
  for (const m of members) {
    const mine = name(m);
    const initial = mine.slice(0, 1).toUpperCase();
    const others = byInitial.get(mine.slice(0, 1).toLowerCase()).filter((o) => o.id !== m.id).map(name);
    if (others.length === 0) {
      labels[m.id] = initial;
      continue;
    }
    const lower = mine.toLowerCase();
    let at = -1;
    for (let i = 1; i < mine.length; i++) {
      if (others.every((o) => o.toLowerCase()[i] !== lower[i])) { at = i; break; }
    }
    labels[m.id] = initial + (at === -1 ? mine.slice(1, 2) : mine[at]).toLowerCase();
  }
  return labels;
}

/**
 * How many people to show, given the top of each person's slot (relative to
 * the strip) and the height of one row. Everyone in rows 1-2 fits: all shown.
 * Anyone below: the last slot of row 2 becomes the "…" button instead.
 */
export function visibleCount(rowTops, rowHeight) {
  const inTwoRows = rowTops.filter((top) => top < 2 * rowHeight - 1).length;
  if (inTwoRows === rowTops.length) return { shown: rowTops.length, more: false };
  return { shown: Math.max(0, inTwoRows - 1), more: true };
}
