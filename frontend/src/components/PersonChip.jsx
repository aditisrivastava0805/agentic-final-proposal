import Avatar from "./Avatar.jsx";

/** Tap to toggle. Selected: teal-soft fill, teal border and a check mark. */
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
      {selected && <span className="chip-check" aria-hidden="true">✓</span>}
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
