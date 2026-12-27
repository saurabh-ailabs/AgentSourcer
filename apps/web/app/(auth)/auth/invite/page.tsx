import { BadLink } from "@/components/bad-link";
import { getInvite } from "@/lib/session";
import { InviteForm } from "./invite-form";

export default async function InvitePage({ searchParams }: PageProps<"/auth/invite">) {
  const { token } = await searchParams;
  const invite = typeof token === "string" ? await getInvite(token) : null;
  // Checked up front, so a used or expired link says so before anyone fills in the form.
  return token && invite ? <InviteForm token={token as string} invite={invite} /> : <BadLink />;
}
