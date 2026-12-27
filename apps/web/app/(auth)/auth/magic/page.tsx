import { BadLink } from "@/components/bad-link";
import { MagicLinkForm } from "./magic-link-form";

export default async function MagicLinkPage({ searchParams }: PageProps<"/auth/magic">) {
  const { token } = await searchParams;
  return typeof token === "string" ? <MagicLinkForm token={token} /> : <BadLink />;
}
