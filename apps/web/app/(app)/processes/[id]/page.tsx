import { notFound, redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { ProcessEditor } from "./process-editor";

export default async function ProcessPage({ params }: PageProps<"/processes/[id]">) {
  const { id } = await params;
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const api = await serverApi();
  const [process, units, teams] = await Promise.all([
    api.GET("/processes/{process_id}", { params: { path: { process_id: id } }, cache: "no-store" }),
    api.GET("/business-units", { cache: "no-store" }),
    api.GET("/teams", { cache: "no-store" }),
  ]);
  if (!process.data) notFound();
  return <ProcessEditor process={process.data} start={process.data} units={units.data ?? []} teams={teams.data ?? []} />;
}
