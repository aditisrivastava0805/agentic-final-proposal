/** Pill button. variant: "primary" (one per screen), "secondary" (outlined) or "text". */
export default function Button({ variant = "primary", type = "button", className = "", ...props }) {
  return <button type={type} className={`btn btn-${variant} ${className}`} {...props} />;
}
