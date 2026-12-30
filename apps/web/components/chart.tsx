"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { DownloadIcon } from "lucide-react";
import { Button } from "@/components/ui/button";

// Charts (DESIGN_SYSTEM §10): one hue (chart slot 1) for a single measure, values in text
// colours, recessive grid, a hover tooltip, and a table view of the same numbers for
// screen readers and anyone who prefers it. CSV downloads the table.

type Cell = string | number;
export type Rows = { head: string[]; body: Cell[][] };

function toCsv({ head, body }: Rows) {
  const esc = (v: Cell) => (/[",\n]/.test(String(v)) ? `"${String(v).replaceAll('"', '""')}"` : String(v));
  return [head, ...body].map((r) => r.map(esc).join(",")).join("\n");
}

export function ChartCard({ title, description, rows, file, children }: { title: string; description?: string; rows: Rows; file: string; children: React.ReactNode }) {
  const t = useTranslations("charts");
  const [table, setTable] = useState(false);
  function download() {
    const url = URL.createObjectURL(new Blob(["\ufeff" + toCsv(rows)], { type: "text/csv" }));
    Object.assign(document.createElement("a"), { href: url, download: `${file}.csv` }).click();
    URL.revokeObjectURL(url);
  }
  return (
    <section className="grid gap-3 rounded-lg border bg-surface p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold">{title}</h3>
          {description && <p className="mt-0.5 text-xs text-muted-foreground">{description}</p>}
        </div>
        <div className="flex shrink-0 gap-1">
          <Button variant="ghost" size="sm" aria-pressed={table} onClick={() => setTable(!table)}>
            {table ? t("showChart") : t("showTable")}
          </Button>
          <Button variant="ghost" size="icon" onClick={download} aria-label={t("download", { name: title })}>
            <DownloadIcon aria-hidden />
          </Button>
        </div>
      </div>
      {table ? <DataTable rows={rows} /> : <div aria-hidden>{children}</div>}
      {!table && <div className="sr-only"><DataTable rows={rows} /></div>}
    </section>
  );
}

function DataTable({ rows }: { rows: Rows }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-xs text-muted-foreground">
          <tr>{rows.head.map((h, i) => <th key={i} scope="col" className={i ? "px-2 py-1.5 text-end font-medium" : "py-1.5 pe-2 text-start font-medium"}>{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y">
          {rows.body.map((r, i) => (
            <tr key={i}>{r.map((c, j) => (j ? <td key={j} className="px-2 py-1.5 text-end tabular-nums">{c}</td> : <th key={j} scope="row" className="py-1.5 pe-2 text-start font-normal">{c}</th>))}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const AXIS = { fontSize: 12, fill: "var(--text-subtle)" };

function Tip({ active, payload, label, format }: { active?: boolean; payload?: { value: number; payload: Record<string, unknown> }[]; label?: string; format: (v: number, p: Record<string, unknown>) => string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md border bg-surface px-2.5 py-1.5 text-xs shadow-sm">
      <div className="font-medium">{label}</div>
      <div className="text-muted-foreground tabular-nums">{format(payload[0].value, payload[0].payload)}</div>
    </div>
  );
}

// Horizontal bars, one per row, each labelled at its end (funnels, source mix).
export function HBars({ data, format }: { data: { name: string; value: number; label: string }[]; format: (v: number, p: Record<string, unknown>) => string }) {
  return (
    <ResponsiveContainer width="100%" height={Math.max(1, data.length) * 36 + 8}>
      <BarChart data={data} layout="vertical" margin={{ top: 0, right: 136, bottom: 0, left: 0 }} barCategoryGap={8}>
        <XAxis type="number" hide domain={[0, "dataMax"]} />
        <YAxis type="category" dataKey="name" width={136} tickLine={false} axisLine={false} tick={AXIS} />
        <Tooltip cursor={{ fill: "var(--surface-subtle)" }} content={<Tip format={format} />} />
        <Bar dataKey="value" fill="var(--chart-1)" radius={[0, 4, 4, 0]} isAnimationActive={false} minPointSize={2}>
          <LabelList dataKey="label" position="right" style={{ fontSize: 12, fill: "var(--foreground)" }} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

// Vertical bars over ordered buckets (a histogram).
export function Columns({ data, format }: { data: { name: string; value: number }[]; format: (v: number, p: Record<string, unknown>) => string }) {
  return (
    <ResponsiveContainer width="100%" height={200}>
      <BarChart data={data} margin={{ top: 16, right: 0, bottom: 0, left: -24 }} barCategoryGap={2}>
        <CartesianGrid vertical={false} stroke="var(--border)" />
        <XAxis dataKey="name" tickLine={false} axisLine={false} tick={AXIS} interval={0} />
        <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={AXIS} />
        <Tooltip cursor={{ fill: "var(--surface-subtle)" }} content={<Tip format={format} />} />
        <Bar dataKey="value" fill="var(--chart-1)" radius={[4, 4, 0, 0]} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}
