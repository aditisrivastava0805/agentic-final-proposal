import Avatar from "./Avatar.jsx";

/** Tap to toggle. Selected: teal-soft fill, teal border and a check mark. The
 *  check's slot is always there (hidden when unselected), so the chip keeps
 *  its width and a row of chips doesn't reflow on a tap. */
export default function PersonChip({ person, selected, onToggle, role }) {
  return (
    <button
      type="button"
      className={`chip ${selected ? "chip-selected" : ""}`}
      aria-pressed={role ? undefined : selected}
      aria-checked={role ? selected : undefined}
      role={role}
      onClick={onToggle}
    >
      <Avatar name={person.name} />
      <span>{person.name}</span>
      <span className={`chip-check ${selected ? "" : "chip-check-off"}`} aria-hidden="true">✓</span>
    </button>
  );
}

/** Chips for a list of people. multiple=false makes it a pick-one group. */
export function PeoplePicker({ people, selected, onChange, multiple = true, label }) {
  const toggle = (id) => {
    if (!multiple) onChange(id);
    else onChange(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);
  };
  const isOn = (id) => (multiple ? selected.includes(id) : selected === id);
  return (
    <div className="chips" role={multiple ? "group" : "radiogroup"} aria-label={label}>
      {people.map((p) => (
        <PersonChip key={p.id} person={p} selected={isOn(p.id)} onToggle={() => toggle(p.id)}
                    role={multiple ? undefined : "radio"} />
      ))}
    </div>
  );
}
