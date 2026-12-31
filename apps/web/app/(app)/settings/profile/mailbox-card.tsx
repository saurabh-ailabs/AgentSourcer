"use client";

import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { CircleAlertIcon, Loader2Icon, MailIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

type Status = Schemas["MailboxStatus"];
type Provider = Status["providers"][number];

// The member's own mailbox (PRD §15): candidate emails go out from it, and replies are read
// back from it. Google and Microsoft through their sign-in page; "test" only in local
// development, delivering to Mailpit.
export function MailboxCard({ status: initial }: { status: Status }) {
  const t = useTranslations("mailbox");
  const router = useRouter();
  const params = useSearchParams();
  const [status, setStatus] = useState(initial);
  const [pending, setPending] = useState<Provider | "remove" | null>(null);
  const box = status.mailbox;

  // Back from Google or Microsoft: say how it went once, then drop the flag from the address.
  const result = params.get("mailbox");
  useEffect(() => {
    if (!result) return;
    if (result === "connected") toast.success(t("connected"));
    else toast.error(t("failed"));
    router.replace("/settings/profile");
  }, [result, router, t]);

  async function connect(provider: Provider) {
    setPending(provider);
    if (provider === "test") {
      const { data } = await api.POST("/me/mailbox/test");
      setPending(null);
      if (!data) return toast.error(t("failed"));
      setStatus(data);
      return toast.success(t("connected"));
    }
    const { data } = await api.POST("/me/mailbox/connect/{provider}", { params: { path: { provider } } });
    if (!data) {
      setPending(null);
      return toast.error(t("failed"));
    }
    window.location.assign(data.url);
  }

  async function disconnect() {
    setPending("remove");
    const { data } = await api.DELETE("/me/mailbox");
    setPending(null);
    if (!data) return toast.error(t("failed"));
    setStatus(data);
    toast.success(t("disconnected"));
  }

  return (
    <section aria-labelledby="mailbox-title" className="grid gap-3">
      <div>
        <h2 id="mailbox-title" className="text-base font-semibold">
          {t("title")}
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">{t("body")}</p>
      </div>
      {box && (
        <div className="flex flex-wrap items-start gap-3 rounded-lg border bg-surface p-4">
          {box.status === "expired" ? (
            <CircleAlertIcon className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
          ) : (
            <MailIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
          )}
          <div className="grid min-w-0 flex-1 gap-1 text-sm">
            <p className="font-medium break-all">{box.email}</p>
            <p className="text-muted-foreground">{box.status === "expired" ? t("expired") : t(`via.${box.provider}`)}</p>
          </div>
          <Button type="button" variant="ghost" size="sm" className="min-h-11" disabled={pending !== null} onClick={() => void disconnect()}>
            {pending === "remove" && <Loader2Icon className="animate-spin" aria-hidden />}
            {t("disconnect")}
          </Button>
        </div>
      )}
      {box?.status === "active" && !box.calendar && box.provider !== "test" && (
        // Connected before interviews existed: one more consent adds the calendar.
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <p className="min-w-0 flex-1 text-muted-foreground">{t("addCalendar")}</p>
          <Button type="button" variant="secondary" disabled={pending !== null} onClick={() => void connect(box.provider)}>
            {pending === box.provider && <Loader2Icon className="animate-spin" aria-hidden />}
            {t("reconnect")}
          </Button>
        </div>
      )}
      {(!box || box.status === "expired") &&
        (status.providers.length ? (
          <div className="flex flex-wrap gap-2">
            {status.providers.map((p) => (
              <Button key={p} type="button" variant={p === "test" ? "ghost" : "secondary"} disabled={pending !== null} onClick={() => void connect(p)}>
                {pending === p && <Loader2Icon className="animate-spin" aria-hidden />}
                {t(`connect.${p}`)}
              </Button>
            ))}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">{t("none")}</p>
        ))}
    </section>
  );
}
