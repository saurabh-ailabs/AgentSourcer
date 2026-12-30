"use client";

import { ImportPanel } from "./import-panel";

// The Candidates page is a server component; the import panel needs the browser.
export function BankImport() {
  return <ImportPanel target={{ kind: "bank" }} onAdded={() => {}} />;
}
