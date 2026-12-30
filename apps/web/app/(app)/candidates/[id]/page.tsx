import { notFound, redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { CandidateView } from "./candidate-view";

export default async function CandidatePage({ params }: PageProps<"/candidates/[id]">) {
  const { id } = await params;
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const api = await serverApi();
  const candidate = await api.GET("/candidates/{candidate_id}", { params: { path: { candidate_id: id } }, cache: "no-store" });
  if (!candidate.data) notFound();
  return <CandidateView candidate={candidate.data} canNote={me.permissions.includes("feedback.give")} canPrivacy={me.permissions.includes("data.export")} timezone={me.profile?.timezone ?? "UTC"} />;
}
