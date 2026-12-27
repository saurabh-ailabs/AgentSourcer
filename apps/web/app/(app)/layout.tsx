import { redirect } from "next/navigation";
import { AppShell } from "@/components/app-shell";
import { getMe } from "@/lib/session";

export default async function AppLayout({ children }: LayoutProps<"/">) {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  if (!me.workspace) redirect("/workspaces");
  return <AppShell me={me}>{children}</AppShell>;
}
