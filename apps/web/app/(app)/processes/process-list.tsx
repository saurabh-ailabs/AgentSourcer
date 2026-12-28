"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { Building2Icon, EyeIcon, GlobeIcon, LockIcon, PencilIcon, PlusIcon, UsersIcon, WorkflowIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { Field } from "@/components/form";
import { FormSheet } from "@/components/form-sheet";
import { SharingFields, type Sharing } from "@/components/sharing-fields";
import { StageChip } from "@/components/stage-chip";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { withUndo } from "@/lib/undo";
import { RowMenu } from "@/components/row-menu";
import { useRun } from "@/lib/use-run";

type Process = Schemas["Process"];
type Template = Schemas["Template"];

export const SHARING_ICON = { tenant: GlobeIcon, bu: Building2Icon, team: UsersIcon, private: LockIcon };

export function ProcessList({
  processes,
  templates,
  units,
  teams,
  canCreate,
}: {
  processes: Process[];
  templates: Template[];
  units: Schemas["BusinessUnit"][];
  teams: Schemas["Team"][];
  canCreate: boolean;
}) {
  const t = useTranslations("processes");
  const c = useTranslations("common");
  const { run } = useRun();
  const [creating, setCreating] = useState(false);
  const [hidden, setHidden] = useState<string[]>([]);
  const visible = processes.filter((p) => !hidden.includes(p.id));

  function archive(p: Process) {
    setHidden((h) => [...h, p.id]);
    const restore = () => setHidden((h) => h.filter((id) => id !== p.id));
    withUndo({
      message: t("archived", { name: p.name }),
      undoLabel: c("undo"),
      undo: restore,
      commit: async () => {
        const err = await run(() => api.DELETE("/processes/{process_id}", { params: { path: { process_id: p.id } } }));
        if (err) {
          restore();
          toast.error(err);
        }
      },
    });
  }

  const newButton = canCreate && (
    <Button onClick={() => setCreating(true)}>
      <PlusIcon aria-hidden />
      {t("new")}
    </Button>
  );

  return (
    <section className="grid gap-4">
      {visible.length === 0 ? (
        <EmptyState icon={WorkflowIcon} title={t("emptyTitle")} body={t("emptyBody")} action={newButton} />
      ) : (
        <>
          <div className="flex justify-end">{newButton}</div>
          <ul className="grid gap-3 md:grid-cols-2">
            {visible.map((p) => {
              const Icon = SHARING_ICON[p.visibility];
              return (
                <li key={p.id} className="relative flex flex-col gap-3 rounded-lg border bg-surface p-4 transition-colors duration-(--duration-fast) ease-standard hover:border-subtle-foreground">
                  <div className="flex items-start gap-3">
                    <div className="min-w-0 flex-1">
                      {/* The whole card opens the editor; the menu sits above the link. */}
                      <Link href={`/processes/${p.id}`} className="truncate text-sm font-medium after:absolute after:inset-0 after:rounded-lg focus-visible:outline-none focus-visible:after:ring-3 focus-visible:after:ring-primary/15">
                        {p.name}
                      </Link>
                      <p className="mt-0.5 flex items-center gap-1 text-xs text-muted-foreground">
                        <Icon className="size-3.5 shrink-0" aria-hidden />
                        <span className="truncate">
                          {t(`visibility.${p.visibility}`)} · {t("stagesCount", { count: p.stages.length })} · {t("version", { version: p.version })}
                        </span>
                      </p>
                    </div>
                    {p.can_edit && (
                      <div className="relative">
                        <RowMenu name={p.name} items={[{ label: t("archive"), onSelect: () => archive(p), destructive: true }]} />
                      </div>
                    )}
                  </div>
                  <ol className="flex flex-wrap gap-1" aria-label={t("stages")}>
                    {p.stages.map((s) => (
                      <li key={s.id}>
                        <StageChip name={s.name} color={s.color} />
                      </li>
                    ))}
                  </ol>
                  {/* A visible way in; the whole card is also a link. */}
                  <Button variant="secondary" size="sm" className="relative w-fit" asChild>
                    <Link href={`/processes/${p.id}`} aria-label={`${p.can_edit ? t("edit") : t("view")}: ${p.name}`} tabIndex={-1}>
                      {p.can_edit ? <PencilIcon aria-hidden /> : <EyeIcon aria-hidden />}
                      {p.can_edit ? t("edit") : t("view")}
                    </Link>
                  </Button>
                </li>
              );
            })}
          </ul>
        </>
      )}
      {creating && <CreateSheet templates={templates} units={units} teams={teams} onClose={() => setCreating(false)} />}
    </section>
  );
}

function CreateSheet({
  templates,
  units,
  teams,
  onClose,
}: {
  templates: Template[];
  units: Schemas["BusinessUnit"][];
  teams: Schemas["Team"][];
  onClose: () => void;
}) {
  const t = useTranslations("processes");
  const f = useTranslations("form");
  const router = useRouter();
  const [template, setTemplate] = useState<string | null>(templates[0]?.key ?? null);
  const [name, setName] = useState(templates[0]?.name ?? "");
  const [sharing, setSharing] = useState<Sharing>({ visibility: "tenant", bu_id: null, team_id: null });
  const [error, setError] = useState<string>();

  function pick(key: string | null) {
    // Keep a name the user typed; otherwise follow the template.
    const old = templates.find((x) => x.key === template)?.name ?? "";
    if (!name || name === old) setName(templates.find((x) => x.key === key)?.name ?? "");
    setTemplate(key);
  }

  // Nothing is saved here: the editor creates the process when the user presses Create.
  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError(f("required"));
    const q = new URLSearchParams({ name: name.trim(), visibility: sharing.visibility });
    if (template) q.set("template", template);
    if (sharing.bu_id) q.set("bu_id", sharing.bu_id);
    if (sharing.team_id) q.set("team_id", sharing.team_id);
    router.push(`/processes/new?${q}`);
  }

  const options = [...templates.map((x) => ({ key: x.key, name: x.name, body: x.description, stages: x.stages })), { key: null, name: t("blank"), body: t("blankBody"), stages: [] }];
  return (
    <FormSheet open onOpenChange={(o) => !o && onClose()} title={t("newTitle")} description={t("newBody")} submitLabel={t("continue")} pending={false} onSubmit={submit}>
      <fieldset className="grid gap-2">
        <legend className="mb-1.5 text-sm font-medium">{t("startFrom")}</legend>
        {options.map((o) => (
          <label key={o.key ?? "blank"} className="flex cursor-pointer items-start gap-3 rounded-md border p-3 has-checked:border-primary has-checked:bg-primary/5">
            <input type="radio" name="template" className="mt-0.5 size-4 accent-primary" checked={template === o.key} onChange={() => pick(o.key)} />
            <span className="grid min-w-0 gap-1.5">
              <span className="text-sm font-medium">{o.name}</span>
              <span className="text-xs text-muted-foreground">{o.body}</span>
              {o.stages.length > 0 && (
                <span className="flex flex-wrap gap-1">
                  {o.stages.map((s) => (
                    <StageChip key={s.name} name={s.name} color={s.color} />
                  ))}
                </span>
              )}
            </span>
          </label>
        ))}
      </fieldset>
      <Field id="process-name" label={t("name")} placeholder={t("namePlaceholder")} maxLength={120} autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} error={error} />
      <SharingFields value={sharing} onChange={setSharing} units={units} teams={teams} />
    </FormSheet>
  );
}
