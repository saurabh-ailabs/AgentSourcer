import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { JobForm } from "../job-form";
import { formLists } from "../lists";

export default async function NewJobPage({ searchParams }: PageProps<"/jobs/new">) {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  if (!me.permissions.includes("jobs.edit")) redirect("/jobs");
  const { process_id, event_id } = await searchParams;
  // From an event: the job joins it on create and starts on the event's default process.
  const event =
    typeof event_id === "string" ? (await (await serverApi()).GET("/events/{event_id}", { params: { path: { event_id } }, cache: "no-store" })).data : undefined;
  return (
    <JobForm
      job={null}
      {...await formLists()}
      me={me.user.id}
      canSeePay={me.permissions.includes("salary.view")}
      startProcess={typeof process_id === "string" ? process_id : (event?.default_process_id ?? undefined)}
      startEvent={event?.can_edit ? event.id : undefined}
    />
  );
}
