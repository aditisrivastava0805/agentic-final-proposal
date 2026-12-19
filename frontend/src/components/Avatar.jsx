// A circle with initials on one of six pastel colors. The color comes from
// the name, so a person always gets the same one (decision 95, avatar.js).

import { avatarColor } from "../avatar.js";

export { avatarColor };

export function initials(name) {
  const words = name.trim().split(/\s+/);
  const letters = words.length > 1 ? words[0][0] + words[words.length - 1][0] : words[0].slice(0, 1);
  return letters.toUpperCase();
}

/** label overrides the initials (the share strip's "Bl" / "Bo", decision 142);
 *  the color still comes from the name. */
export default function Avatar({ name, size = "sm", label }) {
  return (
    <span
      className={`avatar avatar-${size}`}
      style={{ background: `var(--avatar-${avatarColor(name)})` }}
      aria-hidden="true"
    >
      {label ?? initials(name)}
    </span>
  );
}

export function AvatarStack({ people }) {
  return (
    <span className="avatar-stack" aria-label={people.map((p) => p.name).join(", ")}>
      {people.map((p) => <Avatar key={p.id} name={p.name} />)}
    </span>
  );
}
