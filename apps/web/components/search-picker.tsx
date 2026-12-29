"use client";

import { useEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { Loader2Icon, SearchIcon, XIcon } from "lucide-react";
import { cn } from "cn";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export type Option = { id: string; label: string; detail?: string | null };
type Search = (q: string) => Promise<Option[]> | Option[];

// A text box with a list of matches below it (ARIA combobox). With `onText` the typed text is
// the value itself and a pick only fills it in (job title); without it, a pick is the value.
export function SearchBox({
  id,
  placeholder,
  search,
  onPick,
  text,
  onText,
  invalid,
  describedBy,
  disabled,
}: {
  id: string;
  placeholder?: string;
  search: Search;
  onPick: (o: Option) => void;
  text?: string;
  onText?: (v: string) => void;
  invalid?: boolean;
  describedBy?: string;
  disabled?: boolean;
}) {
  const t = useTranslations("picker");
  const [own, setOwn] = useState("");
  const query = text ?? own;
  const [results, setResults] = useState<Option[]>([]);
  const [searched, setSearched] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const q = query.trim();
  const loading = open && q !== "" && searched !== q;
  // Callers pass a new function each render; only the query should start a search.
  const latest = useRef(search);
  useEffect(() => {
    latest.current = search;
  });

  useEffect(() => {
    if (!q || !open) return;
    const timer = setTimeout(async () => {
      setResults(await latest.current(q));
      setSearched(q);
      setActive(0);
    }, 200);
    return () => clearTimeout(timer);
  }, [q, open]);

  function pick(o: Option) {
    onPick(o);
    if (!onText) setOwn("");
    setOpen(false);
  }

  const listId = `${id}-list`;
  const showList = open && q !== "" && !loading && (results.length > 0 || !onText);
  return (
    <div className="relative">
      <SearchIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-subtle-foreground" aria-hidden />
      <Input
        id={id}
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showList && results[active] ? `${listId}-${active}` : undefined}
        aria-invalid={invalid}
        aria-describedby={describedBy}
        autoComplete="off"
        disabled={disabled}
        placeholder={placeholder}
        className="ps-9"
        value={query}
        onChange={(e) => {
          (onText ?? setOwn)(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => {
          if (!showList) return;
          if (e.key === "ArrowDown") setActive((i) => Math.min(i + 1, results.length - 1));
          else if (e.key === "ArrowUp") setActive((i) => Math.max(i - 1, 0));
          else if (e.key === "Enter" && results[active]) pick(results[active]);
          else if (e.key === "Escape") setOpen(false);
          else return;
          e.preventDefault();
        }}
      />
      {loading && <Loader2Icon className="absolute top-1/2 right-3 size-4 -translate-y-1/2 animate-spin text-subtle-foreground" aria-label={t("searching")} />}
      {showList && (
        <ul id={listId} role="listbox" className="absolute inset-x-0 top-full z-50 mt-1 max-h-64 overflow-y-auto rounded-md border bg-popover p-1 text-sm shadow-2">
          {results.length === 0 ? (
            <li className="px-2 py-2 text-muted-foreground">{t("noResults", { query: q })}</li>
          ) : (
            results.map((o, i) => (
              <li
                key={o.id}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={i === active}
                // mousedown, not click: picks before the input's blur closes the list
                onMouseDown={(e) => {
                  e.preventDefault();
                  pick(o);
                }}
                onMouseEnter={() => setActive(i)}
                className="flex min-h-9 cursor-pointer items-center justify-between gap-3 rounded-sm px-2 py-1.5 aria-selected:bg-surface-subtle pointer-coarse:min-h-11"
              >
                <span className="break-words">{o.label}</span>
                {o.detail && <span className="shrink-0 text-xs text-muted-foreground">{o.detail}</span>}
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
}

// Several values as removable chips, added by searching.
export function MultiPicker({
  id,
  label,
  placeholder,
  hint,
  error,
  values,
  onChange,
  search,
  disabled,
  max = 50,
}: {
  id: string;
  label: string;
  placeholder?: string;
  hint?: string;
  error?: string;
  values: Option[];
  onChange: (v: Option[]) => void;
  search: Search;
  disabled?: boolean;
  max?: number;
}) {
  const t = useTranslations("picker");
  const below = `${id}-below`;
  // Already-picked values don't show again in the list.
  const taken = new Set(values.map((v) => v.id));
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      {values.length > 0 && (
        <ul className="flex flex-wrap gap-1.5" aria-label={label}>
          {values.map((v) => (
            <li key={v.id} className="inline-flex max-w-full items-center gap-1 rounded-md border bg-surface-subtle ps-2 text-sm">
              <span className="min-w-0 break-words">{v.label}</span>
              {!disabled && (
                <button
                  type="button"
                  aria-label={t("remove", { name: v.label })}
                  onClick={() => onChange(values.filter((x) => x.id !== v.id))}
                  className="flex size-7 shrink-0 items-center justify-center rounded-sm text-muted-foreground hover:text-foreground focus-visible:ring-3 focus-visible:ring-primary/15 focus-visible:outline-none pointer-coarse:size-9"
                >
                  <XIcon className="size-3.5" aria-hidden />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {!disabled && values.length < max && (
        <SearchBox
          id={id}
          placeholder={placeholder}
          invalid={!!error}
          describedBy={hint || error ? below : undefined}
          search={async (q) => (await search(q)).filter((o) => !taken.has(o.id))}
          onPick={(o) => onChange([...values, o])}
        />
      )}
      {(error || hint) && (
        <p id={below} className={cn("text-xs", error ? "text-danger" : "text-muted-foreground")}>
          {error ?? hint}
        </p>
      )}
    </div>
  );
}
