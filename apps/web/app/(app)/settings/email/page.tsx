import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { EmailSettings } from "./email-settings";

export default async function EmailSettingsPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  if (!me.permissions.includes("comms.send")) return <EmailSettings data={null} canRule={false} />;
  const api = await serverApi();
  const [templates, sequences, rule] = await Promise.all([
    api.GET("/email-templates", { cache: "no-store" }),
    api.GET("/sequences", { cache: "no-store" }),
    api.GET("/settings/contact-rule", { cache: "no-store" }),
  ]);
  const data = templates.data && sequences.data && rule.data ? { templates: templates.data, sequences: sequences.data, rule: rule.data } : null;
  return <EmailSettings data={data} canRule={me.permissions.includes("users.manage")} />;
}
