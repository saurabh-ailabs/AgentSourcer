"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { PencilIcon, Trash2Icon } from "lucide-react";
import type { Schemas } from "api-client";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { PoolNameSheet, nameError } from "../pool-list";

// Rename or delete the pool. Deleting keeps the candidates; Undo makes the pool again with them.
export function PoolActions({ pool }: { pool: Schemas["Pool"] }) {
  const t = useTranslations("bank");
  const c = useTranslations("common");
  const router = useRouter();
  const [renaming, setRenaming] = useState(false);

  async function remove() {
    const { data } = await api.DELETE("/bank/pools/{pool_id}", { params: { path: { pool_id: pool.id } } });
    if (!data) return toast.error(t("errors.generic"));
    router.push("/candidates/pools");
    router.refresh();
    toast.success(t("poolDeleted", { name: pool.name }), {
      duration: 10_000,
      action: {
        label: c("undo"),
        onClick: async () => {
          const made = (await api.POST("/bank/pools", { body: { name: pool.name } })).data;
          if (!made) return toast.error(t("errors.generic"));
          if (data.candidate_ids.length) await api.POST("/bank/pools/{pool_id}/members", { params: { path: { pool_id: made.id } }, body: { ids: data.candidate_ids, filter: null } });
          router.refresh();
        },
      },
    });
  }

  return (
    <div className="flex shrink-0 gap-1">
      <Button variant="ghost" onClick={() => setRenaming(true)} aria-haspopup="dialog" aria-label={t("rename")}>
        <PencilIcon aria-hidden />
        <span className="hidden sm:inline">{t("rename")}</span>
      </Button>
      <Button variant="ghost" onClick={() => void remove()} aria-label={t("delete")}>
        <Trash2Icon aria-hidden />
        <span className="hidden sm:inline">{t("delete")}</span>
      </Button>
      {renaming && (
        <PoolNameSheet
          title={t("renameTitle")}
          submitLabel={t("save")}
          initial={pool.name}
          onClose={() => setRenaming(false)}
          onSave={async (name) => {
            const { error } = await api.PATCH("/bank/pools/{pool_id}", { params: { path: { pool_id: pool.id } }, body: { name } });
            if (error) {
              toast.error(t(nameError(error)));
              return false;
            }
            toast.success(t("poolRenamed", { name }));
            router.refresh();
            return true;
          }}
        />
      )}
    </div>
  );
}
