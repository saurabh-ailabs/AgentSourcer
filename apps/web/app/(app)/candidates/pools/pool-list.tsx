"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { FolderIcon, PlusIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { FormSheet } from "@/components/form-sheet";
import { Cell, DataTable, Row, RowLink } from "@/components/list-view";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";

type Pool = Schemas["Pool"];

// Every talent pool in the workspace (PRD §8.5), each opening its members.
export function PoolList({ pools }: { pools: Pool[] }) {
  const t = useTranslations("bank");
  const locale = useLocale();
  const day = new Intl.DateTimeFormat(locale, { dateStyle: "medium" });
  if (pools.length === 0) return <EmptyState icon={FolderIcon} title={t("poolsEmptyTitle")} body={t("poolsEmptyBody")} />;
  return (
    <>
      <p className="text-sm text-muted-foreground">{t("poolsIntro", { count: pools.length })}</p>
      <DataTable
        columns={[
          { label: t("poolCol.pool") },
          { label: t("poolCol.people"), className: "w-28" },
          { label: t("poolCol.owner"), className: "hidden md:table-cell" },
          { label: t("poolCol.created"), className: "hidden md:table-cell w-36" },
        ]}
      >
        {pools.map((p) => (
          <Row key={p.id}>
            <Cell>
              <RowLink href={`/candidates/pools/${p.id}`}>{p.name}</RowLink>
              <p className="text-xs text-muted-foreground md:hidden">{p.owner_name}</p>
            </Cell>
            <Cell className="tabular-nums">{t("poolMembers", { count: p.count })}</Cell>
            <Cell className="hidden text-muted-foreground md:table-cell">{p.owner_name}</Cell>
            <Cell className="hidden text-muted-foreground md:table-cell">{day.format(new Date(p.created_at))}</Cell>
          </Row>
        ))}
      </DataTable>
    </>
  );
}

// A name in a sheet: used to make a pool and to rename one.
export function PoolNameSheet({ title, description, submitLabel, initial, onClose, onSave }: { title: string; description?: string; submitLabel: string; initial: string; onClose: () => void; onSave: (name: string) => Promise<boolean> }) {
  const t = useTranslations("bank");
  const [name, setName] = useState(initial);
  const [pending, setPending] = useState(false);
  const clean = name.trim().replace(/\s+/g, " ");
  return (
    <FormSheet
      open
      onOpenChange={(v) => !v && onClose()}
      title={title}
      description={description}
      submitLabel={submitLabel}
      pending={pending}
      disabled={!clean || clean === initial}
      onSubmit={async (e) => {
        e.preventDefault();
        setPending(true);
        const ok = await onSave(clean);
        setPending(false);
        if (ok) onClose();
      }}
    >
      <div className="grid gap-1.5">
        <Label htmlFor="pool-name">{t("poolName")}</Label>
        <Input id="pool-name" maxLength={80} placeholder={t("poolPlaceholder")} value={name} onChange={(e) => setName(e.target.value)} autoFocus />
      </div>
    </FormSheet>
  );
}

export function nameError(error: unknown) {
  return (error as { detail?: unknown } | undefined)?.detail === "name_taken" ? "errors.nameTaken" : "errors.generic";
}

export function NewPool() {
  const t = useTranslations("bank");
  const router = useRouter();
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button onClick={() => setOpen(true)} aria-haspopup="dialog">
        <PlusIcon aria-hidden />
        {t("newPool")}
      </Button>
      {open && (
        <PoolNameSheet
          title={t("newPoolTitle")}
          description={t("newPoolBody")}
          submitLabel={t("create")}
          initial=""
          onClose={() => setOpen(false)}
          onSave={async (name) => {
            const { data, error } = await api.POST("/bank/pools", { body: { name } });
            if (!data) {
              toast.error(t(nameError(error)));
              return false;
            }
            router.push(`/candidates/pools/${data.id}`);
            return true;
          }}
        />
      )}
    </>
  );
}
