"use client";

import { useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell as PieCell, LabelList, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { toast } from "sonner";
import { DownloadIcon, FileImageIcon, FileSpreadsheetIcon, TriangleAlertIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";

// Charts (DESIGN_SYSTEM §10): one hue (chart slot 1) for a single measure, values in text
// colours, recessive grid, a hover tooltip, and a table view of the same numbers for
// screen readers and anyone who prefers it. Download: the table as CSV, or the card as a PNG.

type Cell = string | number;
export type Rows = { head: string[]; body: Cell[][] };

function toCsv({ head, body }: Rows) {
  const esc = (v: Cell) => (/[",\n]/.test(String(v)) ? `"${String(v).replaceAll('"', '""')}"` : String(v));
  return [head, ...body].map((r) => r.map(esc).join(",")).join("\n");
}

/** Saves an element as a PNG (twice the screen's pixels), on its own background, leaving out
 * anything marked data-no-export (the card's buttons). */
let fonts: string | undefined; // embedded font CSS, made once (it's most of the wait)

export async function downloadPng(node: HTMLElement, file: string, making: string) {
  const busy = toast.loading(making);
  try {
    const { getFontEmbedCSS, toPng } = await import("html-to-image");
    fonts ??= await getFontEmbedCSS(node);
    let bg = getComputedStyle(node).backgroundColor;
    if (bg === "rgba(0, 0, 0, 0)") bg = getComputedStyle(document.body).backgroundColor;
    const url = await toPng(node, { pixelRatio: 2, backgroundColor: bg, fontEmbedCSS: fonts, filter: (n) => !(n instanceof HTMLElement && "noExport" in n.dataset) });
    Object.assign(document.createElement("a"), { href: url, download: `${file}.png` }).click();
  } finally {
    toast.dismiss(busy);
  }
}

export function ChartCard({ title, description, rows, file, children }: { title: string; description?: string; rows?: Rows; file: string; children: React.ReactNode }) {
  const t = useTranslations("charts");
  const [table, setTable] = useState(false);
  const card = useRef<HTMLElement>(null);
  async function image() {
    if (!card.current) return;
    try {
      await downloadPng(card.current, file, t("imageMaking"));
    } catch {
      toast.error(t("imageFailed"));
    }
  }
  function download() {
    if (!rows) return;
    const url = URL.createObjectURL(new Blob(["\ufeff" + toCsv(rows)], { type: "text/csv" }));
    Object.assign(document.createElement("a"), { href: url, download: `${file}.csv` }).click();
    URL.revokeObjectURL(url);
  }
  return (
    <section ref={card} className="grid h-full min-w-0 grid-cols-1 content-start gap-3 rounded-lg border bg-surface p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold">{title}</h3>
          {description && <p className="mt-0.5 text-xs text-muted-foreground">{description}</p>}
        </div>
        <div data-no-export className="flex shrink-0 gap-1">
          {rows && (
            <Button variant="ghost" size="sm" aria-pressed={table} onClick={() => setTable(!table)}>
              {table ? t("showChart") : t("showTable")}
            </Button>
          )}
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="ghost" size="icon" aria-label={t("download", { name: title })}>
                <DownloadIcon aria-hidden />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              {rows && (
                <DropdownMenuItem onSelect={download}>
                  <FileSpreadsheetIcon aria-hidden />
                  {t("csv")}
                </DropdownMenuItem>
              )}
              <DropdownMenuItem onSelect={() => void image()}>
                <FileImageIcon aria-hidden />
                {t("png")}
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>
      {!rows ? children : table ? <DataTable rows={rows} /> : <div aria-hidden>{children}</div>}
      {rows && !table && <div className="sr-only"><DataTable rows={rows} /></div>}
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

// Categorical slots in fixed order (§10.1); a source keeps its colour whatever is filtered.
export const SLOT = ["var(--chart-1)", "var(--chart-2)", "var(--chart-3)", "var(--chart-4)", "var(--chart-5)", "var(--chart-6)", "var(--chart-7)"];
export const OTHER = "var(--chart-other)";

// One hue, light → dark, for magnitude (heatmaps); text flips to white on the dark end.
export function heat(share: number) {
  const p = Math.round(12 + Math.min(1, Math.max(0, share)) * 88);
  return { background: `color-mix(in oklab, var(--chart-1) ${p}%, var(--card))`, color: p >= 60 ? "white" : "var(--foreground)" };
}

// A funnel whose bar widths are to scale (§10.2): each step centred under the one before, a
// tapered band between them carrying the share that moved on. The biggest drop is flagged
// with an icon and words, never colour alone.
export function Funnel({ steps, value, moved, worst }: { steps: { name: string; value: number }[]; value: (v: number, i: number) => string; moved: (share: number) => string; worst: string }) {
  const max = Math.max(1, steps[0]?.value ?? 0);
  const w = (v: number) => Math.max(1.5, (v / max) * 100);
  const shares = steps.slice(1).map((s, i) => (steps[i].value ? s.value / steps[i].value : 0));
  const low = shares.length ? shares.indexOf(Math.min(...shares.filter((_, i) => steps[i].value > 0), 1)) : -1;
  return (
    <div className="grid grid-cols-[minmax(4.5rem,7rem)_minmax(4rem,1fr)_auto] items-center gap-x-3">
      {steps.map((s, i) => (
        <div key={s.name} className="contents">
          <div className="truncate text-end text-xs font-medium sm:text-sm">{s.name}</div>
          <div className="flex h-8 justify-center">
            <div className="h-full rounded-sm bg-chart-1" style={{ width: `${w(s.value)}%` }} />
          </div>
          <div className="text-xs tabular-nums whitespace-nowrap text-muted-foreground"><span className="text-sm font-semibold text-foreground">{s.value.toLocaleString()}</span> {value(s.value, i)}</div>
          {i < steps.length - 1 && (
            <>
              <div />
              <svg viewBox="0 0 100 20" preserveAspectRatio="none" className="h-5 w-full" aria-hidden>
                <polygon points={`${50 - w(s.value) / 2},0 ${50 + w(s.value) / 2},0 ${50 + w(steps[i + 1].value) / 2},20 ${50 - w(steps[i + 1].value) / 2},20`} style={{ fill: i === low ? "var(--warning-soft)" : "color-mix(in oklab, var(--chart-1) 14%, var(--card))" }} />
              </svg>
              <div className={i === low ? "flex items-center gap-1 text-xs font-semibold text-warning" : "text-xs text-muted-foreground"}>
                {i === low && <TriangleAlertIcon className="size-3.5" aria-hidden />}
                {moved(shares[i])}{i === low && ` · ${worst}`}
              </div>
            </>
          )}
        </div>
      ))}
    </div>
  );
}

// Share of a whole with few slices: a donut with the total in the middle and a legend that
// carries each share as text (slots 3 and 5 need it, §10.1).
export function Donut({ data, total, unit, format }: { data: { name: string; value: number; color: string }[]; total: string; unit: string; format: (v: number) => string }) {
  const sum = data.reduce((a, d) => a + d.value, 0) || 1;
  return (
    <div className="flex flex-wrap items-center gap-5">
      <div className="relative size-36 shrink-0">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={data} dataKey="value" nameKey="name" innerRadius="62%" outerRadius="100%" startAngle={90} endAngle={-270} stroke="var(--card)" strokeWidth={2} isAnimationActive={false}>
              {data.map((d) => <PieCell key={d.name} fill={d.color} />)}
            </Pie>
            <Tooltip content={<Tip format={(v) => format(v)} />} />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 grid place-content-center text-center">
          <div className="text-lg font-semibold tabular-nums">{total}</div>
          <div className="text-xs text-muted-foreground">{unit}</div>
        </div>
      </div>
      <ul className="grid min-w-40 flex-1 gap-1.5 text-sm">
        {data.map((d) => (
          <li key={d.name} className="flex items-center gap-2">
            <span className="size-2.5 shrink-0 rounded-xs" style={{ background: d.color }} />
            <span className="min-w-0 flex-1 truncate">{d.name}</span>
            <span className="font-semibold tabular-nums">{Math.round((d.value / sum) * 100)}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Legend({ items }: { items: { name: string; color: string }[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
      {items.map((s) => (
        <li key={s.name} className="flex items-center gap-1.5"><span className="size-2.5 rounded-xs" style={{ background: s.color }} />{s.name}</li>
      ))}
    </ul>
  );
}

function MultiTip({ active, payload, label }: { active?: boolean; payload?: { value: number; name: string; color: string }[]; label?: string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md border bg-surface px-2.5 py-1.5 text-xs shadow-sm">
      <div className="font-medium">{label}</div>
      {payload.map((p) => (
        <div key={p.name} className="flex items-center gap-1.5 text-muted-foreground tabular-nums"><span className="size-2 rounded-xs" style={{ background: p.color }} />{p.name}: {p.value}</div>
      ))}
    </div>
  );
}

// Columns side by side per bucket, one y-axis (counts of the same unit).
export function GroupedColumns({ data, series, height = 220 }: { data: Record<string, string | number>[]; series: { key: string; name: string; color: string }[]; height?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 8, right: 0, bottom: 0, left: -24 }} barCategoryGap="20%" barGap={2}>
        <CartesianGrid vertical={false} stroke="var(--border)" />
        <XAxis dataKey="label" tickLine={false} axisLine={false} tick={AXIS} minTickGap={8} />
        <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={AXIS} />
        <Tooltip cursor={{ fill: "var(--surface-subtle)" }} content={<MultiTip />} />
        {series.map((x) => <Bar key={x.key} dataKey={x.key} name={x.name} fill={x.color} radius={[3, 3, 0, 0]} isAnimationActive={false} />)}
      </BarChart>
    </ResponsiveContainer>
  );
}

// A running total over time.
export function AreaTrend({ data, name, height = 180 }: { data: { label: string; value: number }[]; name: string; height?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <AreaChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: -16 }}>
        <CartesianGrid vertical={false} stroke="var(--border)" />
        <XAxis dataKey="label" tickLine={false} axisLine={false} tick={AXIS} minTickGap={16} />
        <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={AXIS} domain={["dataMin", "auto"]} />
        <Tooltip content={<MultiTip />} />
        <Area dataKey="value" name={name} type="monotone" stroke="var(--chart-1)" strokeWidth={2} fill="var(--chart-1)" fillOpacity={0.12} isAnimationActive={false} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

// A small trend line beside a headline number; the number and its words carry the meaning.
export function Spark({ values }: { values: number[] }) {
  if (values.length < 2) return null;
  const max = Math.max(...values), min = Math.min(...values);
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * 96 + 2},${26 - ((v - min) / (max - min || 1)) * 22}`).join(" ");
  return (
    <svg viewBox="0 0 100 28" className="h-7 w-24" aria-hidden>
      <polyline points={pts} fill="none" stroke="var(--chart-1)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}
