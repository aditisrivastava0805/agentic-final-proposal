import Field from "./Field.jsx";

/** Right-aligned dollars with a fixed "$". Keeps the typed text; draft.js parses it. */
export default function MoneyInput({ value, onChange, placeholder = "0.00", ...props }) {
  return (
    <Field {...props}>
      {(inputProps) => (
        <div className="money-input">
          <span className="money-input-sign" aria-hidden="true">$</span>
          <input className="input money" inputMode="decimal" autoComplete="off"
                 placeholder={placeholder} value={value}
                 onChange={(e) => onChange(e.target.value)} {...inputProps} />
        </div>
      )}
    </Field>
  );
}
