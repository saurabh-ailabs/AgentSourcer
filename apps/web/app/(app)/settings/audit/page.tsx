import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { AuditLog } from "./audit-log";

export default async function AuditPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  // 403 below whole-workspace reach or without audit.view: the page shows its no-access state.
  const client = await serverApi();
  const { data } = me.permissions.includes("audit.view") ? await client.GET("/settings/audit", { cache: "no-store" }) : { data: undefined };
  const { data: members } = data ? await client.GET("/members", { cache: "no-store" }) : { data: undefined };
  return (
    <AuditLog
      initial={data ?? null}
      people={(members ?? []).map((m) => ({ id: m.user_id, name: m.full_name || m.email }))}
      timezone={me.profile?.timezone ?? "UTC"}
    />
  );
}
