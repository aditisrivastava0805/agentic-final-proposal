import { useId } from "react";

/** Label above, input, then helper or error text below. */
export default function Field({ label, error, helper, optional, children, className = "" }) {
  const id = useId();
  const noteId = `${id}-note`;
  const note = error || helper;
  return (
    <div className={`field ${className}`}>
      <label htmlFor={id} className="field-label">
        {label}{optional && <span className="muted"> (optional)</span>}
      </label>
      {children({ id, "aria-invalid": error ? true : undefined,
                  "aria-describedby": note ? noteId : undefined })}
      {note && <p id={noteId} className={error ? "field-error" : "field-helper"}>{note}</p>}
    </div>
  );
}

export function TextInput({ value, onChange, type = "text", placeholder, autoFocus, ...fieldProps }) {
  return (
    <Field {...fieldProps}>
      {(inputProps) => (
        <input className="input" type={type} value={value} placeholder={placeholder}
               autoFocus={autoFocus} onChange={(e) => onChange(e.target.value)} {...inputProps} />
      )}
    </Field>
  );
}
