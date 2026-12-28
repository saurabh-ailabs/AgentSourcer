import { redirect } from "next/navigation";
import { getMe } from "@/lib/session";
import { JobForm } from "../job-form";
import { formLists } from "../lists";

export default async function NewJobPage({ searchParams }: PageProps<"/jobs/new">) {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  if (!me.permissions.includes("jobs.edit")) redirect("/jobs");
  const { process_id } = await searchParams;
  return (
    <JobForm
      job={null}
      {...await formLists()}
      me={me.user.id}
      canSeePay={me.permissions.includes("salary.view")}
      startProcess={typeof process_id === "string" ? process_id : undefined}
    />
  );
}
