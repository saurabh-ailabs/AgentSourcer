import { toast } from "sonner";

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
  let undone = false;
  let done = false;
  const finish = () => {
    if (undone || done) return;
    done = true;
    void commit();
  };
  toast(message, {
    duration: 10_000,
    action: {
      label: undoLabel,
      onClick: () => {
        undone = true;
        undo();
      },
    },
    onAutoClose: finish,
    onDismiss: finish,
  });
}
