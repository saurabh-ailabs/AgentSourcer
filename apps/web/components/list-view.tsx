"use client";

import Link from "next/link";
import { SearchIcon } from "lucide-react";
import { cn } from "cn";
import { Input } from "@/components/ui/input";

// List pages (DESIGN_SYSTEM §4.3): a full-width filter strip pinned under the top bar, then a
// full-width table. On phones the table keeps its first and status columns; the rest folds into
// the first cell's second line (`hidden md:table-cell` cells + a `md:hidden` line).

type Option<K extends string> = { key: K; label: string; count: number };

export function FilterBar<K extends string>({
  label,
  options,
  value,
  onChange,
  search,
  onSearch,
  searchLabel,
}: {
  label: string;
  options: Option<K>[];
  value: K;
  onChange: (key: K) => void;
  search: string;
  onSearch: (q: string) => void;
  searchLabel: string;
}) {
  return (
    <div className="sticky top-14 z-10 flex flex-col gap-x-6 border-b bg-background px-4 sm:flex-row sm:items-center sm:justify-between md:px-5 xl:px-6">
      {/* Filters, not page tabs: buttons that say which one is on. */}
      <div role="group" aria-label={label} className="flex max-w-full gap-5 overflow-x-auto [scrollbar-width:none]">
        {options.map((o) => (
          <button
            key={o.key}
            type="button"
            aria-pressed={value === o.key}
            onClick={() => onChange(o.key)}
            className="flex h-11 shrink-0 items-center gap-1.5 border-b-2 border-transparent text-sm text-muted-foreground transition-colors duration-(--duration-fast) ease-standard hover:text-foreground focus-visible:-outline-offset-2 aria-pressed:border-primary aria-pressed:font-medium aria-pressed:text-foreground"
          >
            {o.label}
            <span className="rounded-sm bg-surface-subtle px-1.5 text-xs tabular-nums text-muted-foreground">{o.count}</span>
          </button>
        ))}
      </div>
      <SearchField label={searchLabel} value={search} onChange={onSearch} className="pb-3 sm:w-64 sm:shrink-0 sm:py-2" />
    </div>
  );
}

export function SearchField({ label, value, onChange, className }: { label: string; value: string; onChange: (q: string) => void; className?: string }) {
  return (
    <div className={className}>
      <div className="relative">
        <SearchIcon className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
        <Input type="search" aria-label={label} placeholder={label} value={value} onChange={(e) => onChange(e.target.value)} className="ps-9" />
      </div>
    </div>
  );
}

export const matchesSearch = (text: string, q: string) => text.toLocaleLowerCase().includes(q.trim().toLocaleLowerCase());

export function DataTable({ columns, children }: { columns: { label: string; className?: string }[]; children: React.ReactNode }) {
  return (
    <div className="overflow-hidden rounded-lg border bg-surface">
      <table className="w-full text-sm">
        <thead className="bg-surface-subtle text-xs text-muted-foreground">
          <tr>
            {columns.map((c, i) => (
              <th key={i} scope="col" className={cn("h-9 px-4 text-start font-medium", c.className)}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">{children}</tbody>
      </table>
    </div>
  );
}

// A row the whole of which opens `href`; controls in it need `relative z-1` to sit above the link.
export function Row({ children }: { children: React.ReactNode }) {
  return <tr className="relative transition-colors duration-(--duration-fast) ease-standard hover:bg-surface-subtle">{children}</tr>;
}

export function Cell({ className, children }: { className?: string; children?: React.ReactNode }) {
  return <td className={cn("px-4 py-2.5 align-middle", className)}>{children}</td>;
}

export function RowLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link href={href} className="font-medium break-words after:absolute after:inset-0 focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-ring">
      {children}
    </Link>
  );
}

export function NoMatch({ children }: { children: React.ReactNode }) {
  return <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">{children}</p>;
}
