"use client";

import { useState } from "react";

// The open tab lives in ?tab=, so a reload or a shared link opens the same tab. It replaces the
// history entry: switching tabs doesn't make Back walk through every tab.
export function useUrlTab<T extends string>(tabs: readonly T[], initial: string | string[] | undefined) {
  const [tab, setTab] = useState<T>(tabs.find((x) => x === initial) ?? tabs[0]);
  function select(next: T) {
    setTab(next);
    const url = new URL(window.location.href);
    if (next === tabs[0]) url.searchParams.delete("tab");
    else url.searchParams.set("tab", next);
    window.history.replaceState(window.history.state, "", url);
  }
  return [tab, select] as const;
}
