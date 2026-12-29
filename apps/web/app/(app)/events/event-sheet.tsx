"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import type { Schemas } from "api-client";
import { Field } from "@/components/form";
import { FormSheet } from "@/components/form-sheet";
import { placeLabel } from "@/components/location-fields";
import { MultiPicker, type Option } from "@/components/search-picker";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";

type Event = Schemas["Event"];
export type EventLists = {
  units: Schemas["BusinessUnit"][];
  teams: Schemas["Team"][];
  members: Schemas["Member"][];
  processes: Schemas["Process"][];
  me: string;
};
const TYPES: Event["type"][] = ["hiring_drive", "campus", "location", "project", "custom"];
const STATUSES: Event["status"][] = ["planned", "active", "closed"];

// Create or edit an event in a sheet: its few fields don't need a page.
export function EventSheet({ event, lists, onClose }: { event: Event | null; lists: EventLists; onClose: (saved?: Event) => void }) {
  const t = useTranslations("events");
  const f = useTranslations("events.fields");
  const e = useTranslations("settings.errors");
  const locale = useLocale();
  const router = useRouter();
  const unitName = (id: string) => lists.units.find((u) => u.id === id)?.name ?? "…";
  const [name, setName] = useState(event?.name ?? "");
  const [type, setType] = useState<Event["type"]>(event?.type ?? "hiring_drive");
  const [status, setStatus] = useState<Event["status"]>(event?.status ?? "planned");
  const [start, setStart] = useState(event?.start_date ?? "");
  const [end, setEnd] = useState(event?.end_date ?? "");
  const [description, setDescription] = useState(event?.description ?? "");
  const [places, setPlaces] = useState<Option[]>((event?.locations ?? []).map((p) => ({ id: String(p.id), label: placeLabel(p, locale) })));
  const [units, setUnits] = useState<Option[]>((event?.bu_ids ?? []).map((id) => ({ id, label: unitName(id) })));
  const [owner, setOwner] = useState(event?.owner_id ?? lists.me);
  const [team, setTeam] = useState(event?.team_id ?? "");
  const [process, setProcess] = useState(event?.default_process_id ?? "");
  const [errors, setErrors] = useState<{ name?: string; end?: string }>({});
  const [pending, setPending] = useState(false);
  const people = lists.members.filter((m) => m.status === "active");
  // Archived processes can't be picked, but an event already using one keeps showing it.
  const choices = lists.processes.filter((p) => p.status !== "archived" || p.id === event?.default_process_id);

  async function submit(ev: React.FormEvent) {
    ev.preventDefault();
    const found = { name: name.trim() ? undefined : f("required"), end: start && end && end < start ? f("endBeforeStart") : undefined };
    setErrors(found);
    if (found.name || found.end) return;
    const body: Schemas["EventIn"] = {
      name: name.trim(),
      type,
      status,
      description: description.trim() || null,
      start_date: start || null,
      end_date: end || null,
      location_ids: places.map((p) => Number(p.id)),
      bu_ids: units.map((u) => u.id),
      owner_id: owner,
      team_id: team || null,
      default_process_id: process || null,
    };
    setPending(true);
    const res = event ? await api.PUT("/events/{event_id}", { params: { path: { event_id: event.id } }, body }) : await api.POST("/events", { body });
    setPending(false);
    if (!res.data) {
      const key = (res.error as { detail?: unknown } | undefined)?.detail;
      return toast.error(res.response.status === 403 ? e("forbidden") : typeof key === "string" && e.has(key as "generic") ? e(key as "generic") : e("generic"));
    }
    toast.success(event ? t("saved") : t("created", { name: res.data.name }));
    if (!event) return router.push(`/events/${res.data.id}`);
    onClose(res.data);
    router.refresh();
  }

  const searchPlaces = async (q: string) =>
    ((await api.GET("/places", { params: { query: { q } } })).data ?? []).map((x) => ({ id: String(x.id), label: placeLabel(x, locale), detail: x.timezone }));
  const searchUnits = (q: string) => lists.units.filter((u) => u.name.toLowerCase().includes(q.toLowerCase())).map((u) => ({ id: u.id, label: u.name }));

  return (
    <FormSheet open onOpenChange={(o) => !o && onClose()} title={event ? t("editTitle") : t("newTitle")} description={event ? undefined : t("newBody")} submitLabel={event ? t("save") : t("create")} pending={pending} onSubmit={submit}>
      <Field id="event-name" label={f("name")} placeholder={f("namePlaceholder")} maxLength={120} autoComplete="off" value={name} onChange={(x) => setName(x.target.value)} error={errors.name} />
      <div className="grid grid-cols-2 gap-3">
        <div className="grid gap-1.5">
          <Label htmlFor="event-type">{f("type")}</Label>
          <Select id="event-type" value={type} onChange={(x) => setType(x.target.value as Event["type"])}>
            {TYPES.map((x) => (
              <option key={x} value={x}>
                {t(`type.${x}`)}
              </option>
            ))}
          </Select>
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="event-status">{f("status")}</Label>
          <Select id="event-status" value={status} onChange={(x) => setStatus(x.target.value as Event["status"])}>
            {STATUSES.map((x) => (
              <option key={x} value={x}>
                {t(`status.${x}`)}
              </option>
            ))}
          </Select>
        </div>
        <Field id="event-start" label={f("start")} type="date" value={start} onChange={(x) => setStart(x.target.value)} />
        <Field id="event-end" label={f("end")} type="date" value={end} onChange={(x) => setEnd(x.target.value)} error={errors.end} />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="event-description">{f("description")}</Label>
        <textarea
          id="event-description"
          rows={3}
          maxLength={2000}
          placeholder={f("descriptionPlaceholder")}
          value={description}
          onChange={(x) => setDescription(x.target.value)}
          className="min-h-20 w-full rounded-md border border-input bg-surface px-3 py-2 text-sm outline-none placeholder:text-subtle-foreground focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-primary/15 pointer-coarse:text-base"
        />
      </div>
      <MultiPicker id="event-places" label={f("locations")} placeholder={f("locationsPlaceholder")} values={places} onChange={setPlaces} search={searchPlaces} max={20} />
      <MultiPicker id="event-units" label={f("units")} placeholder={f("unitsPlaceholder")} hint={f("unitsHint")} values={units} onChange={setUnits} search={searchUnits} max={20} />
      <div className="grid grid-cols-2 gap-3">
        <div className="grid min-w-0 gap-1.5">
          <Label htmlFor="event-owner">{f("owner")}</Label>
          <Select id="event-owner" value={owner} onChange={(x) => setOwner(x.target.value)}>
            {!people.some((m) => m.user_id === owner) && <option value={owner}>…</option>}
            {people.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.full_name || m.email}
              </option>
            ))}
          </Select>
        </div>
        <div className="grid min-w-0 gap-1.5">
          <Label htmlFor="event-team">{f("team")}</Label>
          <Select id="event-team" value={team} onChange={(x) => setTeam(x.target.value)}>
            <option value="">{f("noTeam")}</option>
            {lists.teams.map((x) => (
              <option key={x.id} value={x.id}>
                {x.name}
              </option>
            ))}
          </Select>
        </div>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="event-process">{f("process")}</Label>
        <Select id="event-process" value={process} aria-describedby="event-process-hint" onChange={(x) => setProcess(x.target.value)}>
          <option value="">{f("noProcess")}</option>
          {choices.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </Select>
        <p id="event-process-hint" className="text-xs text-muted-foreground">
          {f("processHint")}
        </p>
      </div>
    </FormSheet>
  );
}
