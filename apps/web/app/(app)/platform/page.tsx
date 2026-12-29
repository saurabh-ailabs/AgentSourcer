import { notFound, redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { PlatformTenants } from "./platform-tenants";

export default async function PlatformPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  if (!me.platform_admin) notFound();
  const { data } = await (await serverApi()).GET("/platform/tenants", { cache: "no-store" });
  return <PlatformTenants tenants={data ?? []} currentId={me.workspace?.id ?? ""} />;
}
