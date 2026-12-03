// A circle with initials on one of six pastel colors. The color comes from
// the name, so a person always gets the same one.

const COLORS = 6;

export function avatarColor(name) {
  let sum = 0;
  for (const ch of name) sum += ch.codePointAt(0);
  return (sum % COLORS) + 1;
}

export function initials(name) {
  const words = name.trim().split(/\s+/);
  const letters = words.length > 1 ? words[0][0] + words[words.length - 1][0] : words[0].slice(0, 1);
  return letters.toUpperCase();
}

export default function Avatar({ name, size = "sm" }) {
  return (
    <span
      className={`avatar avatar-${size}`}
      style={{ background: `var(--avatar-${avatarColor(name)})` }}
      aria-hidden="true"
    >
      {initials(name)}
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
