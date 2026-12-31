import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { MailboxCard } from "./mailbox-card";
import { ProfileForm } from "./profile-form";

export default async function ProfilePage() {
  const me = await getMe();
  if (!me?.profile) redirect("/sign-in");
  const canEmail = me.permissions.includes("comms.send");
  const mailbox = canEmail ? (await (await serverApi()).GET("/me/mailbox", { cache: "no-store" })).data : undefined;
  return (
    <div className="grid max-w-lg gap-10">
      <ProfileForm user={me.user} profile={me.profile} />
      {mailbox && (
        <div className="border-t pt-8">
          <MailboxCard status={mailbox} />
        </div>
      )}
    </div>
  );
}
