// The guided add-outing flow, steps 1-5. Steps 2-4 edit receipts[current];
// review lists every receipt (decision 62).
//
// The draft, the step and Save's client_key are kept in sessionStorage
// (decision 89), so a refresh picks up where it left off. A refresh keeps the
// same router location key; opening the flow again is a new key, and then a
// saved draft is only picked up if it's for the same group (or none was given).

import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { useApi } from "../api.js";
import { newDraft, reserveRowIds } from "../draft.js";
import { clearDraft, draftFits, draftHasContent, loadDraft, saveDraft } from "../draftStore.js";
import Button from "../components/Button.jsx";
import StepGroup from "./steps/StepGroup.jsx";
import StepReceipt from "./steps/StepReceipt.jsx";
import StepResults from "./steps/StepResults.jsx";
import StepWhoHad from "./steps/StepWhoHad.jsx";
import StepReview from "./steps/StepReview.jsx";

const STEPS = [null, StepGroup, StepReceipt, StepResults, StepWhoHad, StepReview];

function freshState(groupId) {
  return { draft: { ...newDraft(), groupId }, step: 1, saveKey: null, restored: false };
}

function startState(locationKey, hubGroupId) {
  const groupId = Number.isInteger(hubGroupId) ? hubGroupId : null;
  const saved = loadDraft();
  if (!draftFits(saved, locationKey, groupId)) return freshState(groupId);
  reserveRowIds(saved.draft);
  return { draft: saved.draft, step: saved.step, saveKey: saved.saveKey,
           restored: draftHasContent(saved) };
}

export default function NewOuting() {
  // "Add an outing" on a group hub opens the flow with that group picked.
  const location = useLocation();
  const [state, setState] = useState(() => startState(location.key, location.state?.groupId));
  const { draft, step, saveKey, restored } = state;
  const group = useApi(draft.groupId === null ? null : `/groups/${draft.groupId}`);

  useEffect(() => { window.scrollTo(0, 0); }, [step]);
  useEffect(() => {
    saveDraft({ draft, step, saveKey, openedKey: location.key });
  }, [draft, step, saveKey, location.key]);

  const setDraft = (change) => setState((s) => ({
    ...s, draft: typeof change === "function" ? change(s.draft) : change,
  }));
  const goTo = (next) => setState((s) => ({ ...s, step: next, restored: false }));
  const setSaveKey = (key) => setState((s) => ({ ...s, saveKey: key }));
  const startOver = () => {
    clearDraft();
    setState(freshState(Number.isInteger(location.state?.groupId) ? location.state.groupId : null));
  };

  const receipt = draft.receipts[draft.current];
  const setReceipt = (change) => setDraft((d) => ({
    ...d,
    receipts: d.receipts.map((r, i) => (i === d.current ? { ...r, ...change(r) } : r)),
  }));

  const Step = STEPS[step];
  return (
    <>
      {restored && (
        <p className="muted small restored-note">
          Picked up your draft where you left off.{" "}
          <Button variant="text" onClick={startOver}>Start over</Button>
        </p>
      )}
      <Step
        draft={draft}
        setDraft={setDraft}
        receipt={receipt}
        setReceipt={setReceipt}
        group={group}
        goTo={goTo}
        saveKey={saveKey}
        setSaveKey={setSaveKey}
      />
    </>
  );
}
