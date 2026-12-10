// S-C (decisions 127, 128): saved splits are named sets of people. These
// compare sets of person ids; nothing here touches money.

/** Same people, in any order. */
export function matchesSet(selected, ids) {
  return selected.length === ids.length && ids.every((id) => selected.includes(id));
}

/** Offer "Save these people": 2 or more picked, not simply everyone, and not
 *  already a saved split. */
export function splitWorthSaving(selected, memberIds, saved) {
  if (selected.length < 2) return false;
  if (memberIds.length > 0 && matchesSet(selected, memberIds)) return false;
  return !saved.some((s) => matchesSet(selected, s.person_ids));
}
