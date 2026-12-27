import { BadLink } from "@/components/bad-link";
import { SwitchAccount } from "@/components/switch-account";
import { getInvite, getMe, sameEmail } from "@/lib/session";
import { InviteForm } from "./invite-form";

export default async function InvitePage({ searchParams }: PageProps<"/auth/invite">) {
  const { token } = await searchParams;
  if (typeof token !== "string") return <BadLink />;
  // Checked up front, so a used or expired link says so before anyone fills in the form.
  const [invite, me] = await Promise.all([getInvite(token), getMe()]);
  if (!invite) return <BadLink />;
  if (me && !sameEmail(me.user.email, invite.email)) {
    return <SwitchAccount kind="invite" current={me.user.email} target={invite.email} />;
  }
  return <InviteForm token={token} invite={invite} />;
}
