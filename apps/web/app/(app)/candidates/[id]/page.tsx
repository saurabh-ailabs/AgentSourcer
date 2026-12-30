import { notFound, redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { CandidateView } from "./candidate-view";

export default async function CandidatePage({ params }: PageProps<"/candidates/[id]">) {
  const { id } = await params;
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const api = await serverApi();
  const path = { params: { path: { candidate_id: id } }, cache: "no-store" } as const;
  const [candidate, applications] = await Promise.all([api.GET("/candidates/{candidate_id}", path), api.GET("/candidates/{candidate_id}/applications", path)]);
  if (!candidate.data) notFound();
  return <CandidateView candidate={candidate.data} applications={applications.data ?? []} canNote={me.permissions.includes("feedback.give")} canPrivacy={me.permissions.includes("data.export")} timezone={me.profile?.timezone ?? "UTC"} />;
}
