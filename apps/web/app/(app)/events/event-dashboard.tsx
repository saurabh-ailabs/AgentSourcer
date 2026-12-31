"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { LockIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { WIDGETS, type Data, type WidgetId } from "../dashboards/widgets";

// PRD §11.2: the combined funnel, the jobs side by side, where they are, a daily trend for
// short drives, and who needs action. A fixed set; the workspace dashboard is the one to customize.
const LAYOUT: [WidgetId, string][] = [
  ["kpis", "md:col-span-2 xl:col-span-6"], ["funnel", "xl:col-span-3"], ["trend", "xl:col-span-3"],
  ["compare", "md:col-span-2 xl:col-span-6"], ["due", "xl:col-span-3"], ["where", "xl:col-span-3"],
  ["waits", "md:col-span-2 xl:col-span-6"],
];

type Range = "event" | "all";

export function EventDashboard({ event }: { event: Schemas["Event"] }) {
  const t = useTranslations("dashboards");
  const locale = useLocale();
  const dated = !!event.start_date;
  const [range, setRange] = useState<Range>(dated ? "event" : "all");
  const [data, setData] = useState<Data | null>(null);
  const [denied, setDenied] = useState(false);

  useEffect(() => {
    // The event's own dates (the whole last day included), so a short drive reads day by day.
    const day = 86_400_000;
    const since = range === "event" && event.start_date ? new Date(event.start_date).toISOString() : undefined;
    const until = range === "event" && event.end_date ? new Date(new Date(event.end_date).getTime() + day).toISOString() : undefined;
    let live = true;
    void api.GET("/dashboards/workspace", { params: { query: { event_id: event.id, since, until } } }).then(({ data: d, response }) => {
      if (!live) return;
      setDenied(response.status === 403);
      setData(d ?? null);
    });
    return () => {
      live = false;
    };
  }, [event.id, event.start_date, event.end_date, range]);

  if (denied) return <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;

  const fmt = (d: string) => new Date(d).toLocaleDateString(locale, { day: "numeric", month: "short", timeZone: "UTC" });
  const ranges: [Range, string][] = [
    ...(dated ? [["event", t("eventDates")] as [Range, string]] : []),
    ["all", t("rangesShort.all")],
  ];

  return (
    <div className="grid min-w-0 gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <div role="radiogroup" aria-label={t("range")} className="flex rounded-md bg-surface-subtle p-0.5">
          {ranges.map(([r, label]) => (
            <button key={r} type="button" role="radio" aria-checked={range === r} onClick={() => { setData(null); setRange(r); }}
              className={cn("h-8 rounded-sm px-3 text-sm font-medium transition-colors duration-(--duration-fast) ease-standard pointer-coarse:h-11",
                range === r ? "bg-surface text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground")}>
              {label}
            </button>
          ))}
        </div>
        {range === "event" && event.start_date && (
          <span className="text-sm text-muted-foreground">{t("eventDays", { start: fmt(event.start_date), end: event.end_date ? fmt(event.end_date) : "…" })}</span>
        )}
      </div>
      {!data ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-6" role="status" aria-label={t("loading")}>
          {LAYOUT.map(([id, span]) => <div key={id} className={cn("h-48 animate-pulse rounded-lg bg-surface-subtle motion-reduce:animate-none", span, id === "kpis" && "h-28")} />)}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-6">
          {LAYOUT.map(([id, span]) => {
            const Widget = WIDGETS[id];
            return <div key={id} className={cn("grid min-w-0 grid-cols-1 content-start", span)}><Widget data={data} /></div>;
          })}
        </div>
      )}
    </div>
  );
}
