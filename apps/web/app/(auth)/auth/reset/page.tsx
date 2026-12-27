import { ResetConfirmForm, ResetRequestForm } from "./reset-forms";

// Without a token: ask for the reset email. With one (from the email): choose a new password.
export default async function ResetPage({ searchParams }: PageProps<"/auth/reset">) {
  const { token } = await searchParams;
  return typeof token === "string" ? <ResetConfirmForm token={token} /> : <ResetRequestForm />;
}
