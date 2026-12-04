// Accessible tabs (WAI-ARIA tabs pattern, automatic activation): a tablist of
// buttons with aria-selected and a roving tabIndex, so Tab enters the list
// once and ←/→/Home/End move between tabs. Panels use <TabPanel>.

import { useRef } from "react";
import { nextTabIndex } from "../hubTabs.js";

export const tabId = (idBase, key) => `${idBase}-tab-${key}`;
export const panelId = (idBase, key) => `${idBase}-panel-${key}`;

export default function Tabs({ tabs, selected, onSelect, idBase, label }) {
  const refs = useRef([]);
  const onKeyDown = (event, index) => {
    const next = nextTabIndex(event.key, index, tabs.length);
    if (next === null) return;
    event.preventDefault();
    refs.current[next]?.focus();
    onSelect(tabs[next].key);
  };
  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {tabs.map((t, index) => {
        const isSelected = t.key === selected;
        return (
          <button
            key={t.key}
            ref={(el) => { refs.current[index] = el; }}
            type="button"
            role="tab"
            id={tabId(idBase, t.key)}
            aria-selected={isSelected}
            aria-controls={panelId(idBase, t.key)}
            tabIndex={isSelected ? 0 : -1}
            className={`tab ${isSelected ? "tab-selected" : ""}`}
            onClick={() => onSelect(t.key)}
            onKeyDown={(event) => onKeyDown(event, index)}
          >
            {t.label}
          </button>
        );
      })}
    </div>
  );
}

/** A tab's panel. Hidden panels stay mounted, so their data isn't fetched again. */
export function TabPanel({ idBase, tabKey, selected, children }) {
  return (
    <div role="tabpanel" id={panelId(idBase, tabKey)} aria-labelledby={tabId(idBase, tabKey)}
         tabIndex={0} hidden={tabKey !== selected} className="stack tab-panel">
      {children}
    </div>
  );
}
