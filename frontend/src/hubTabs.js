// The group hub's tabs (decision 105). The tab lives in the URL query
// (?tab=history), so refresh, back/forward and shared links keep it.
// Outings is the default and has no param.

export const HUB_TABS = [
  { key: "outings", label: "Outings" },
  { key: "history", label: "History" },
  { key: "insights", label: "Insights" },
  { key: "activity", label: "Activity" },   // S-D (decision 136)
];

export const DEFAULT_TAB = "outings";

/** The selected tab from URLSearchParams; anything unknown is Outings. */
export function tabFromSearch(params) {
  const tab = params.get("tab");
  return HUB_TABS.some((t) => t.key === tab) ? tab : DEFAULT_TAB;
}

/** The query for a tab: the default tab has none, so /groups/4 stays clean. */
export function searchForTab(key) {
  return key === DEFAULT_TAB ? {} : { tab: key };
}

/** Arrow-key movement in a tablist: ←/→ wrap, Home/End jump. null for other keys. */
export function nextTabIndex(key, index, count) {
  switch (key) {
    case "ArrowRight": return (index + 1) % count;
    case "ArrowLeft": return (index - 1 + count) % count;
    case "Home": return 0;
    case "End": return count - 1;
    default: return null;
  }
}
