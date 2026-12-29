import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/badge";
import type { RegionContext } from "@/lib/api";
import { useDistrictName } from "@/lib/districts";
import { cn } from "@/lib/utils";

const round = (people: number) => Math.round(people).toLocaleString();

interface RegionPickerProps {
  regions: RegionContext[];
  selected: string[];
  onToggle: (pcode: string) => void;
}

export function RegionPicker({ regions, selected, onToggle }: RegionPickerProps) {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const name = useDistrictName();
  const needle = query.toLowerCase();
  const filtered = regions.filter(
    (r) => r.name.toLowerCase().includes(needle) || name(r.pcode, r.name).includes(query),
  );
  const largest = Math.max(...regions.map((r) => r.at_risk_population), 1);
  const selectedSet = new Set(selected);

  return (
    <div>
      <input
        type="text"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder={t("decide.regionSearch")}
        className="mb-2 w-full rounded-md border border-input bg-surface-raised px-2.5 py-1.5 text-sm text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      />
      <div className="mb-2 flex gap-4 text-2xs text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-sm bg-hazard-flood" />
          {t("risk.hazard.flood")}
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-sm bg-hazard-landslide" />
          {t("risk.hazard.landslide")}
        </span>
      </div>
      <ul className="flex max-h-64 flex-col gap-1 overflow-y-auto pr-1">
        {filtered.map((r) => {
          const on = selectedSet.has(r.pcode);
          return (
            <li key={r.pcode}>
              <button
                type="button"
                role="switch"
                aria-checked={on}
                onClick={() => onToggle(r.pcode)}
                className={cn(
                  "flex w-full items-center gap-2 rounded-md border px-2.5 py-1.5 text-left transition-colors",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  on
                    ? "border-primary/50 bg-primary/10"
                    : "border-border bg-surface-raised hover:bg-accent",
                )}
              >
                <span
                  className={cn(
                    "flex h-4 w-4 shrink-0 items-center justify-center rounded border",
                    on ? "border-primary bg-primary" : "border-muted-foreground",
                  )}
                  aria-hidden
                >
                  {on && <span className="h-2 w-2 rounded-sm bg-primary-foreground" />}
                </span>
                <span className="flex flex-1 flex-col">
                  <span className="flex items-center gap-1.5">
                    <span className="text-sm text-foreground">{name(r.pcode, r.name)}</span>
                    {r.is_access_impaired && <Badge variant="warn">{t("decide.accessTag")}</Badge>}
                  </span>
                  <span className="text-2xs text-muted-foreground">
                    {t("decide.atRisk")} {round(r.at_risk_population)}
                  </span>
                  <span
                    className="mt-1 flex h-1.5 gap-0.5"
                    style={{ width: `${Math.max(2, (r.at_risk_population / largest) * 100)}%` }}
                    title={`${t("decide.floodShort")} ${round(r.flood_exposed)}, ${t("decide.landslideShort")} ${round(r.landslide_exposed)}`}
                  >
                    {r.flood_exposed > 0 && (
                      <span
                        className="rounded-sm bg-hazard-flood"
                        style={{ flexGrow: r.flood_exposed }}
                      />
                    )}
                    {r.landslide_exposed > 0 && (
                      <span
                        className="rounded-sm bg-hazard-landslide"
                        style={{ flexGrow: r.landslide_exposed }}
                      />
                    )}
                  </span>
                </span>
              </button>
            </li>
          );
        })}
        {filtered.length === 0 && (
          <li className="px-1 py-2 text-2xs text-muted-foreground">{t("decide.noRegions")}</li>
        )}
      </ul>
    </div>
  );
}
