// "Scan receipt" (X3): choose a photo, get the itemized editor filled in. A
// scan is only a suggestion; it saves nothing. Hidden when the app can't scan.

import { useEffect, useRef, useState } from "react";
import { api, useApi } from "../api.js";
import { fromScan, hasAmounts, scanWarnings } from "../draft.js";
import Button from "./Button.jsx";
import Card from "./Card.jsx";
import { ErrorMessage, Loading } from "./States.jsx";

const MAX_BYTES = 10 * 1024 * 1024; // the API's limit too
const PHOTO_TYPES = "image/jpeg,image/png,image/webp,image/heic,image/heif,.heic,.heif";

// Where the photo is read. On a phone (decision 141) the reading still happens
// on the computer running the app, so "this Mac" would be the wrong device.
const WHERE = {
  vision: { laptop: "Read on this Mac. The photo isn't saved.",
            touch: "Read by the app on your computer, not sent anywhere else. The photo isn't saved." },
};

const IDLE = { status: "idle" };

/** A phone or tablet (decision 141): the main pointer is a finger. Guarded,
 *  so a browser without matchMedia gets the desktop button. */
export function isTouchScreen(w = globalThis.window) {
  try {
    return Boolean(w?.matchMedia?.("(pointer: coarse)").matches);
  } catch {
    return false;
  }
}

export default function ScanReceipt({ receipt, setReceipt, onScanned }) {
  const available = useApi("/scan");
  const [state, setState] = useState(IDLE); // idle | reading | error | replace | done
  const input = useRef(null);
  const camera = useRef(null);
  const [touch] = useState(isTouchScreen);
  const request = useRef(null);
  const latest = useRef(receipt); // what's typed when the scan comes back
  latest.current = receipt;
  useEffect(() => () => request.current?.abort(), []);

  const scanner = available.data?.scanner;
  if (!scanner) return null;

  const fill = (result) => {
    setReceipt((r) => fromScan(result.draft, r));
    setState({ status: "done", result });
    onScanned?.();
  };

  const read = async (file) => {
    if (file.size > MAX_BYTES) {
      setState({ status: "error", message: "That photo is too big. The limit is 10 MB." });
      return;
    }
    const controller = new AbortController();
    request.current = controller;
    setState({ status: "reading" });
    try {
      const result = await api("/scan", { method: "POST", file, signal: controller.signal });
      if (controller.signal.aborted) return;
      if (hasAmounts(latest.current)) setState({ status: "replace", result });
      else fill(result);
    } catch (e) {
      if (!controller.signal.aborted) setState({ status: "error", message: e.message });
    }
  };

  const choose = (event) => {
    const file = event.target.files[0];
    event.target.value = ""; // so the same photo can be chosen again
    if (file) read(file);
  };

  const cancel = () => {
    request.current?.abort();
    setState(IDLE);
  };

  return (
    <>
      <div className="stack-tight">
        {touch ? (
          // Decision 141: on a phone, straight to the rear camera, or pick a
          // photo already taken. Without `capture` the phone offers its library.
          <div className="scan-choices">
            <Button variant="secondary" disabled={state.status === "reading"}
                    onClick={() => camera.current.click()}>
              Take a photo
            </Button>
            <Button variant="secondary" disabled={state.status === "reading"}
                    onClick={() => input.current.click()}>
              Choose a photo
            </Button>
            <input ref={camera} type="file" accept={PHOTO_TYPES} capture="environment" hidden
                   aria-label="Take a receipt photo" onChange={choose} />
          </div>
        ) : (
          <Button variant="secondary" disabled={state.status === "reading"}
                  onClick={() => input.current.click()}>
            Scan receipt
          </Button>
        )}
        <input ref={input} type="file" accept={PHOTO_TYPES} hidden aria-label="Receipt photo"
               onChange={choose} />
        <p className="muted small">{WHERE[scanner]?.[touch ? "touch" : "laptop"]}</p>
      </div>
      {state.status === "reading" && (
        <Card>
          <Loading label="Reading your receipt…" />
          <div className="actions"><Button variant="text" onClick={cancel}>Cancel</Button></div>
        </Card>
      )}
      {state.status === "error" && <ErrorMessage message={state.message} />}
      {state.status === "replace" && (
        <Card>
          <p>Replace what's typed here with the scanned receipt?</p>
          <div className="actions">
            <Button variant="text" onClick={cancel}>Keep mine</Button>
            <Button variant="secondary" onClick={() => fill(state.result)}>Replace</Button>
          </div>
        </Card>
      )}
      {state.status === "done" && <ScanResult result={state.result} />}
    </>
  );
}

function ScanResult({ result }) {
  const warnings = scanWarnings(result);
  if (warnings.length === 0) {
    return (
      <p className="check check-ok" role="status">
        Scanned, and it adds up. Check it against the paper, then tap Next.
      </p>
    );
  }
  return (
    <div className="check check-off" role="alert">
      <p>Scanned, but check a few things:</p>
      {warnings.map((text) => <p key={text} className="small">{text}</p>)}
    </div>
  );
}
