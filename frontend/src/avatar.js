// Which of the six avatar colors (--avatar-1 .. --avatar-6) a person gets.
// It comes from the name, so a person always gets the same color everywhere.
//
// Decision 95: FNV-1a, a standard small string hash, replacing a plain sum of
// character codes. The sum gave near-identical names the same color (Alex,
// Blair, Emery and Harper all landed on pale blue). The hash's top bits pick
// the color, since they are spread more evenly than the bottom ones.

export const AVATAR_COLORS = 6;

export function fnv1a(text) {
  let hash = 0x811c9dc5;
  for (const ch of text) {
    hash ^= ch.codePointAt(0);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash;
}

/** 1..6, for var(--avatar-N). */
export function avatarColor(name) {
  return Math.floor((fnv1a(name) / 2 ** 32) * AVATAR_COLORS) + 1;
}
