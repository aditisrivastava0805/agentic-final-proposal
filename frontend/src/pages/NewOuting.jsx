// The guided add-outing flow, steps 1-5. The draft lives in React state only
// (decision 71: a refresh loses it in W1). Steps 2-4 edit receipts[current];
// review lists every receipt (decision 62).

import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { useApi } from "../api.js";
import { newDraft } from "../draft.js";
import StepGroup from "./steps/StepGroup.jsx";
import StepReceipt from "./steps/StepReceipt.jsx";
import StepResults from "./steps/StepResults.jsx";
import StepWhoHad from "./steps/StepWhoHad.jsx";
import StepReview from "./steps/StepReview.jsx";

const STEPS = [null, StepGroup, StepReceipt, StepResults, StepWhoHad, StepReview];

export default function NewOuting() {
  // "Add an outing" on a group hub opens the flow with that group picked.
  const location = useLocation();
  const [draft, setDraft] = useState(() => {
    const groupId = location.state?.groupId;
    return { ...newDraft(), groupId: Number.isInteger(groupId) ? groupId : null };
  });
  const [step, setStep] = useState(1);
  const group = useApi(draft.groupId === null ? null : `/groups/${draft.groupId}`);

  useEffect(() => { window.scrollTo(0, 0); }, [step]);

  const receipt = draft.receipts[draft.current];
  const setReceipt = (change) => setDraft((d) => ({
    ...d,
    receipts: d.receipts.map((r, i) => (i === d.current ? { ...r, ...change(r) } : r)),
  }));

  const Step = STEPS[step];
  return (
    <Step
      draft={draft}
      setDraft={setDraft}
      receipt={receipt}
      setReceipt={setReceipt}
      group={group}
      goTo={setStep}
    />
  );
}
