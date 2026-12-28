import { BadLink } from "@/components/bad-link";
import { SwitchAccount } from "@/components/switch-account";
import { getLinkEmail, getMe, sameEmail } from "@/lib/session";
import { ResetConfirmForm, ResetRequestForm } from "./reset-forms";

// Without a token: ask for the reset email. With one (from the email): choose a new password.
export default async function ResetPage({ searchParams }: PageProps<"/auth/reset">) {
  const { token } = await searchParams;
  if (typeof token !== "string") return <ResetRequestForm />;
  const [email, me] = await Promise.all([getLinkEmail(token, "password_reset"), getMe()]);
  if (!email) return <BadLink />;
  if (me && !sameEmail(me.user.email, email)) {
    return <SwitchAccount kind="reset" current={me.user.email} target={email} />;
  }
  return <ResetConfirmForm token={token} />;
}
