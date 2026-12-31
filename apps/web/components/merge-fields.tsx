"use client";

import { useTranslations } from "next-intl";
import { Button } from "@/components/ui/button";

const MERGE_FIELDS = ["first_name", "full_name", "job_title", "company_name", "sender_name"] as const;

// Buttons that put a {{field}} where the cursor is in the body (or at its end).
export function MergeFields({ target, onInsert }: { target: React.RefObject<HTMLTextAreaElement | null>; onInsert: (value: string) => void }) {
  const t = useTranslations("email");
  function insert(field: string) {
    const el = target.current;
    const token = `{{${field}}}`;
    if (!el) return onInsert(token);
    const start = el.selectionStart ?? el.value.length;
    const end = el.selectionEnd ?? start;
    onInsert(el.value.slice(0, start) + token + el.value.slice(end));
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(start + token.length, start + token.length);
    });
  }
  return (
    <div className="grid gap-1.5">
      <p className="text-xs text-muted-foreground">{t("fields.label")}</p>
      <div className="flex flex-wrap gap-1.5">
        {MERGE_FIELDS.map((f) => (
          <Button key={f} type="button" variant="secondary" size="sm" onClick={() => insert(f)}>
            {t(`fields.${f}`)}
          </Button>
        ))}
      </div>
    </div>
  );
}
