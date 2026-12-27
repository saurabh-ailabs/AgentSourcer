import { BadLink } from "@/components/bad-link";
import { InviteForm } from "./invite-form";

export default async function InvitePage({ searchParams }: PageProps<"/auth/invite">) {
  const { token } = await searchParams;
  return typeof token === "string" ? <InviteForm token={token} /> : <BadLink />;
}
