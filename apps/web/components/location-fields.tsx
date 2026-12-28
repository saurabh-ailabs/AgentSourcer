"use client";

import { useEffect, useId, useMemo, useState, useSyncExternalStore } from "react";
import { useLocale, useTranslations } from "next-intl";
import { Loader2Icon, MapPinIcon, XIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";

export type Place = Schemas["Place"];
export type Location = { place: Place | null; timezone: string | null };

export function placeLabel(place: Place, locale: string) {
  const country = new Intl.DisplayNames([locale], { type: "region" }).of(place.country_code);
  return `${place.name}, ${country ?? place.country_code}`;
}

// "14:32" in a timezone, for showing someone's local time.
export function localTime(timezone: string, locale: string) {
  return new Intl.DateTimeFormat(locale, { hour: "2-digit", minute: "2-digit", timeZone: timezone }).format(new Date());
}

// City (searched as you type) and working timezone. Picking a city fills in its timezone;
// the timezone can still be changed, e.g. for someone working to head-office hours.
export function LocationFields({ value, onChange }: { value: Location; onChange: (v: Location) => void }) {
  const t = useTranslations("location");
  return (
    <>
      <CityPicker
        label={t("city")}
        value={value.place}
        onChange={(place) => onChange({ place, timezone: place ? place.timezone : value.timezone })}
      />
      <TimezoneSelect value={value.timezone} onChange={(timezone) => onChange({ ...value, timezone })} />
    </>
  );
}

function CityPicker({ label, value, onChange }: { label: string; value: Place | null; onChange: (p: Place | null) => void }) {
  const t = useTranslations("location");
  const locale = useLocale();
  const id = useId();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Place[]>([]);
  const [searched, setSearched] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const loading = open && query.trim() !== "" && searched !== query.trim();

  useEffect(() => {
    const q = query.trim();
    if (!q) return;
    const timer = setTimeout(async () => {
      const { data } = await api.GET("/places", { params: { query: { q } } });
      setResults(data ?? []);
      setSearched(q);
      setActive(0);
    }, 200);
    return () => clearTimeout(timer);
  }, [query]);

  function pick(place: Place) {
    onChange(place);
    setQuery("");
    setOpen(false);
  }

  if (value) {
    return (
      <div className="grid gap-1.5">
        <Label>{label}</Label>
        <div className="flex h-9 items-center gap-2 rounded-md border border-input bg-surface ps-3 pe-1 text-sm pointer-coarse:h-11">
          <MapPinIcon className="size-4 shrink-0 text-subtle-foreground" aria-hidden />
          <span className="min-w-0 flex-1 truncate">{placeLabel(value, locale)}</span>
          <button
            type="button"
            onClick={() => onChange(null)}
            aria-label={t("clear")}
            className="flex size-7 items-center justify-center rounded-sm text-muted-foreground hover:bg-surface-subtle hover:text-foreground focus-visible:ring-3 focus-visible:ring-primary/15 focus-visible:outline-none pointer-coarse:size-9"
          >
            <XIcon className="size-4" aria-hidden />
          </button>
        </div>
        <p className="text-xs text-muted-foreground">{t("cityHint")}</p>
      </div>
    );
  }

  const listId = `${id}-list`;
  const showList = open && query.trim() !== "" && !loading;
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <div className="relative">
        <MapPinIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-subtle-foreground" aria-hidden />
        <Input
          id={id}
          role="combobox"
          aria-expanded={showList}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={showList && results[active] ? `${listId}-${active}` : undefined}
          autoComplete="off"
          placeholder={t("cityPlaceholder")}
          className="ps-9"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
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
        {loading && (
          <Loader2Icon className="absolute top-1/2 right-3 size-4 -translate-y-1/2 animate-spin text-subtle-foreground" aria-hidden />
        )}
        {showList && (
          <ul
            id={listId}
            role="listbox"
            className="absolute inset-x-0 top-full z-50 mt-1 max-h-64 overflow-y-auto rounded-md border bg-popover p-1 text-sm shadow-2"
          >
            {results.length === 0 ? (
              <li className="px-2 py-2 text-muted-foreground">{t("noResults", { query: query.trim() })}</li>
            ) : (
              results.map((place, i) => (
                <li
                  key={place.id}
                  id={`${listId}-${i}`}
                  role="option"
                  aria-selected={i === active}
                  // mousedown, not click: picks before the input's blur closes the list
                  onMouseDown={(e) => {
                    e.preventDefault();
                    pick(place);
                  }}
                  onMouseEnter={() => setActive(i)}
                  className="flex min-h-9 cursor-pointer items-center justify-between gap-3 rounded-sm px-2 py-1.5 aria-selected:bg-surface-subtle pointer-coarse:min-h-11"
                >
                  <span className="truncate">{placeLabel(place, locale)}</span>
                  <span className="shrink-0 text-xs text-muted-foreground">{place.timezone}</span>
                </li>
              ))
            )}
          </ul>
        )}
      </div>
      <p className="text-xs text-muted-foreground">{t("cityHint")}</p>
    </div>
  );
}

function TimezoneSelect({ value, onChange }: { value: string | null; onChange: (tz: string | null) => void }) {
  const t = useTranslations("location");
  const id = useId();
  // The zone list differs between Node and browsers, so it is built in the browser only
  // (no hydration mismatch); the server renders just the current value.
  const inBrowser = useSyncExternalStore(
    () => () => {},
    () => true,
    () => false,
  );
  // ~400 IANA zones with their current UTC offset, e.g. "Asia/Kolkata (GMT+5:30)".
  const zones = useMemo(
    () =>
      (inBrowser ? Intl.supportedValuesOf("timeZone") : []).map((zone) => {
        const offset = new Intl.DateTimeFormat("en", { timeZone: zone, timeZoneName: "shortOffset" })
          .formatToParts(new Date())
          .find((p) => p.type === "timeZoneName")?.value;
        return { zone, label: `${zone.replaceAll("_", " ")} (${offset})` };
      }),
    [inBrowser],
  );
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{t("timezone")}</Label>
      <Select id={id} value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}>
        <option value="">{t("timezoneNone")}</option>
        {/* A zone the browser doesn't list (older alias) still shows as selected. */}
        {value && !zones.some((z) => z.zone === value) && <option value={value}>{value}</option>}
        {zones.map((z) => (
          <option key={z.zone} value={z.zone}>
            {z.label}
          </option>
        ))}
      </Select>
    </div>
  );
}
