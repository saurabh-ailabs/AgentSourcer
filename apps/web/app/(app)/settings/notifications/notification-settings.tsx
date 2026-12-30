"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import type { Schemas } from "api-client";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

type Prefs = Schemas["Preferences"];
type Choice = Schemas["Choice"];

// Each person picks, per event, the bell and/or email, and one daily email instead of each
// one (PRD §5.7). Admins also set what new people start with.
export function NotificationSettings({ initial }: { initial: Prefs }) {
  const t = useTranslations("notificationSettings");
  const [mine, setMine] = useState(initial.choices);
  const [digest, setDigest] = useState(initial.email_digest);
  const [defaults, setDefaults] = useState(initial.defaults);
  const [pending, setPending] = useState(false);

  async function saveMine() {
    setPending(true);
    const { data } = await api.PUT("/settings/notifications", { body: { choices: mine, email_digest: digest } });
    setPending(false);
    if (data) toast.success(t("saved"));
    else toast.error(t("failed"));
  }

  async function saveDefaults() {
    if (!defaults) return;
    setPending(true);
    const { data } = await api.PUT("/settings/notifications/defaults", { body: { choices: defaults } });
    setPending(false);
    if (data) toast.success(t("defaultsSaved"));
    else toast.error(t("failed"));
  }

  return (
    <div className="grid max-w-2xl gap-10">
      <section aria-labelledby="notif-mine" className="grid gap-4">
        <div>
          <h2 id="notif-mine" className="text-base font-semibold">
            {t("title")}
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">{t("body")}</p>
        </div>
        <ChoiceTable id="mine" choices={mine} onChange={setMine} />
        <label className="flex min-h-11 items-start gap-3 text-sm">
          <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-primary" checked={digest} onChange={(e) => setDigest(e.target.checked)} />
          <span className="grid gap-0.5">
            <span className="font-medium">{t("digest")}</span>
            <span className="text-muted-foreground">{t("digestHint")}</span>
          </span>
        </label>
        <div>
          <Button onClick={() => void saveMine()} disabled={pending}>
            {t("save")}
          </Button>
        </div>
      </section>

      {defaults && (
        <section aria-labelledby="notif-defaults" className="grid gap-4 border-t pt-8">
          <div>
            <h2 id="notif-defaults" className="text-base font-semibold">
              {t("defaultsTitle")}
            </h2>
            <p className="mt-1 text-sm text-muted-foreground">{t("defaultsBody")}</p>
          </div>
          <ChoiceTable id="defaults" choices={defaults} onChange={setDefaults} />
          <div>
            <Button variant="secondary" onClick={() => void saveDefaults()} disabled={pending}>
              {t("saveDefaults")}
            </Button>
          </div>
        </section>
      )}
    </div>
  );
}

function ChoiceTable({ id, choices, onChange }: { id: string; choices: Choice[]; onChange: (c: Choice[]) => void }) {
  const t = useTranslations("notificationSettings");
  const set = (type: Choice["type"], patch: Partial<Choice>) => onChange(choices.map((c) => (c.type === type ? { ...c, ...patch } : c)));
  return (
    <table className="w-full text-sm">
      <thead>
        <tr className="border-b text-xs text-muted-foreground">
          <th scope="col" className="py-2 text-start font-medium">
            {t("event")}
          </th>
          <th scope="col" className="w-20 py-2 text-center font-medium">
            {t("inApp")}
          </th>
          <th scope="col" className="w-20 py-2 text-center font-medium">
            {t("email")}
          </th>
        </tr>
      </thead>
      <tbody className="divide-y">
        {choices.map((c) => (
          <tr key={c.type}>
            <th scope="row" id={`${id}-${c.type}`} className="py-2 pe-3 text-start font-normal break-words">
              {t(`types.${c.type}`)}
            </th>
            <td className="text-center">
              <label className="inline-flex size-11 items-center justify-center">
                <input type="checkbox" className="size-4 accent-primary" aria-label={`${t(`types.${c.type}`)}: ${t("inApp")}`} checked={c.in_app} onChange={(e) => set(c.type, { in_app: e.target.checked })} />
              </label>
            </td>
            <td className="text-center">
              <label className="inline-flex size-11 items-center justify-center">
                <input type="checkbox" className="size-4 accent-primary" aria-label={`${t(`types.${c.type}`)}: ${t("email")}`} checked={c.email} onChange={(e) => set(c.type, { email: e.target.checked })} />
              </label>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
