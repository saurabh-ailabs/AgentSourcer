import { redirect } from "next/navigation";
import { AppShell } from "@/components/app-shell";
import { getMe, serverApi } from "@/lib/session";

export default async function AppLayout({ children }: LayoutProps<"/">) {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  if (!me.workspace) redirect("/workspaces");
  // shortcut: counted on each full load; the bell and email digests come with notifications.
  const alerts = (await (await serverApi()).GET("/bank/alerts", { cache: "no-store" })).data?.new ?? 0;
  return (
    <AppShell me={me} alerts={alerts}>
      {children}
    </AppShell>
  );
}
