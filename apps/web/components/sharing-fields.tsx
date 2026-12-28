"use client";

import { useTranslations } from "next-intl";
import type { Schemas } from "api-client";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";

export type Sharing = Pick<Schemas["ProcessIn"], "visibility" | "bu_id" | "team_id">;
const VISIBILITY: Sharing["visibility"][] = ["tenant", "bu", "team", "private"];

// Who a process is shared with: the workspace, one business unit, one team, or only its owner.
export function SharingFields({
  value,
  onChange,
  units,
  teams,
  disabled,
}: {
  value: Sharing;
  onChange: (v: Sharing) => void;
  units: Schemas["BusinessUnit"][];
  teams: Schemas["Team"][];
  disabled?: boolean;
}) {
  const t = useTranslations("processes");
  const choose = (visibility: Sharing["visibility"]) =>
    onChange({
      visibility,
      bu_id: visibility === "bu" ? (value.bu_id ?? units[0]?.id ?? null) : null,
      team_id: visibility === "team" ? (value.team_id ?? teams[0]?.id ?? null) : null,
    });
  return (
    <div className="grid gap-3">
      <div className="grid gap-1.5">
        <Label htmlFor="sharing">{t("sharing")}</Label>
        <Select
          id="sharing"
          value={value.visibility}
          disabled={disabled}
          onChange={(e) => choose(e.target.value as Sharing["visibility"])}
          aria-describedby="sharing-hint"
        >
          {VISIBILITY.map((v) => (
            <option key={v} value={v} disabled={(v === "bu" && !units.length) || (v === "team" && !teams.length)}>
              {t(`visibility.${v}`)}
            </option>
          ))}
        </Select>
        <p id="sharing-hint" className="text-xs text-muted-foreground">
          {t("sharingHint")}
        </p>
      </div>
      {value.visibility === "bu" && (
        <div className="grid gap-1.5">
          <Label htmlFor="sharing-bu">{t("pickBu")}</Label>
          <Select id="sharing-bu" value={value.bu_id ?? ""} disabled={disabled} onChange={(e) => onChange({ ...value, bu_id: e.target.value })}>
            {units.map((u) => (
              <option key={u.id} value={u.id}>
                {u.parent_id ? `— ${u.name}` : u.name}
              </option>
            ))}
          </Select>
        </div>
      )}
      {value.visibility === "team" && (
        <div className="grid gap-1.5">
          <Label htmlFor="sharing-team">{t("pickTeam")}</Label>
          <Select id="sharing-team" value={value.team_id ?? ""} disabled={disabled} onChange={(e) => onChange({ ...value, team_id: e.target.value })}>
            {teams.map((tm) => (
              <option key={tm.id} value={tm.id}>
                {tm.name}
              </option>
            ))}
          </Select>
        </div>
      )}
    </div>
  );
}
