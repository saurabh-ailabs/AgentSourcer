import { redirect } from "next/navigation";
import { BadLink } from "@/components/bad-link";
import { SwitchAccount } from "@/components/switch-account";
import { getLinkEmail, getMe, sameEmail } from "@/lib/session";
import { MagicLinkForm } from "./magic-link-form";

export default async function MagicLinkPage({ searchParams }: PageProps<"/auth/magic">) {
  const { token } = await searchParams;
  if (typeof token !== "string") return <BadLink />;
  const [email, me] = await Promise.all([getLinkEmail(token, "magic_link"), getMe()]);
  if (!email) return <BadLink />;
  if (me) {
    if (sameEmail(me.user.email, email)) redirect("/"); // already signed in as them
    return <SwitchAccount kind="magic" current={me.user.email} target={email} />;
  }
  return <MagicLinkForm token={token} />;
}
