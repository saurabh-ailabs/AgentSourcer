import { redirect } from "next/navigation";
import { getMe } from "@/lib/session";
import { ProfileForm } from "./profile-form";

export default async function ProfilePage() {
  const me = await getMe();
  if (!me?.profile) redirect("/sign-in");
  return <ProfileForm user={me.user} profile={me.profile} />;
}
