import { redirect } from "next/navigation";
import { getMe } from "@/lib/session";
import { SignInForm } from "./sign-in-form";

export default async function SignInPage() {
  if (await getMe()) redirect("/");
  return <SignInForm />;
}
