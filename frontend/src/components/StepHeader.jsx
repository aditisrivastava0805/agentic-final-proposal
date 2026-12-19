export const STEP_COUNT = 5; // decision 68: the flow ends at Save outing

export default function StepHeader({ step, title, subtitle }) {
  return (
    <header className="step-header">
      <p className="step-count">Step {step} of {STEP_COUNT}</p>
      <div className="progress" role="progressbar" aria-valuemin={1}
           aria-valuemax={STEP_COUNT} aria-valuenow={step} aria-label="Progress">
        <div className="progress-fill" style={{ width: `${(step / STEP_COUNT) * 100}%` }} />
      </div>
      <h1 className="display">{title}</h1>
      {subtitle && <p className="muted">{subtitle}</p>}
    </header>
  );
}

/** Back and Next, pinned to the bottom of the screen on phones. `above` sits
 *  over the buttons in the same bar (step 4's share strip, decision 142). */
export function StepFooter({ children, above = null }) {
  return (
    <div className="step-footer">
      {above && <div className="step-footer-above">{above}</div>}
      <div className="step-footer-inner">{children}</div>
    </div>
  );
}
