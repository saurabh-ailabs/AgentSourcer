import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { AuthHeading } from "@/components/auth-heading";
import { getMe } from "@/lib/session";
import { SignOutButton, WorkspaceList } from "./workspace-list";

export default async function WorkspacesPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const t = await getTranslations("workspaces");
  if (me.workspaces.length === 0) {
    return (
      <>
        <AuthHeading title={t("noneTitle")} body={t("noneBody")} />
        <SignOutButton />
      </>
    );
  }
  return (
    <>
      <AuthHeading title={t("title")} body={t("body")} />
      <WorkspaceList workspaces={me.workspaces} currentId={me.workspace?.id} />
    </>
  );
}
