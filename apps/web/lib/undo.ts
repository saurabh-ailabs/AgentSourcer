import { toast } from "sonner";
import { sendNextAsKeepalive } from "@/lib/api";

// Actions waiting out their Undo window, so they can be sent if the page goes away first.
const pending = new Set<() => void>();

// Reload, closing the tab or leaving the app would otherwise drop the action unsent. On mobile a
// hidden page can be killed without pagehide, so hiding sends too (and ends the Undo window).
function flush() {
  if (pending.size === 0) return;
  sendNextAsKeepalive();
  for (const send of [...pending]) send();
}
if (typeof window !== "undefined") {
  window.addEventListener("pagehide", flush);
  document.addEventListener("visibilitychange", () => document.visibilityState === "hidden" && flush());
}

// DESIGN_SYSTEM §8.2: destructive actions show an Undo toast for 10 s instead of asking first.
// `commit` runs when the toast closes without Undo; `undo` restores what the UI already hid.
export function withUndo({
  message,
  undoLabel,
  commit,
  undo,
}: {
  message: string;
  undoLabel: string;
  commit: () => void | Promise<void>;
  undo: () => void;
}) {
  let settled = false;
  const finish = () => {
    if (settled) return;
    settled = true;
    pending.delete(finish);
    toast.dismiss(id);
    void commit();
  };
  const id = toast(message, {
    duration: 10_000,
    action: {
      label: undoLabel,
      onClick: () => {
        if (settled) return;
        settled = true;
        pending.delete(finish);
        undo();
      },
    },
    onAutoClose: finish,
    onDismiss: finish,
  });
  pending.add(finish);
}
