import { useTranslation } from "react-i18next";

import { Skeleton } from "@/components/ui/skeleton";
import type { RoadLengths } from "@/features/sense/kpis";
import type { ScenarioTotals } from "@/lib/api";

const nf = (v: number) => Math.round(v).toLocaleString();

function Kpi({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div className="min-w-[10rem] flex-1 px-4 py-2.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 text-xl font-semibold tabular-nums text-foreground">{value}</dd>
      <dd className="text-2xs text-muted-foreground">{sub}</dd>
    </div>
  );
}

interface KpiStripProps {
  totals: ScenarioTotals | undefined;
  roads: RoadLengths | null;
}

/** Headline figures for the scenario, computed by the API over its districts. */
export function KpiStrip({ totals, roads }: KpiStripProps) {
  const { t } = useTranslation();
  if (!totals) return <Skeleton className="h-[4.75rem] w-full shrink-0" />;
  const hasLosses = totals.deaths != null;
  return (
    <dl className="flex shrink-0 divide-x divide-border overflow-x-auto rounded-lg border border-border bg-surface">
      <Kpi
        label={t("sense.kpi.population")}
        value={nf(totals.population)}
        sub={t("sense.kpi.populationSub", { count: totals.districts })}
      />
      <Kpi
        label={t("sense.kpi.flood")}
        value={nf(totals.flood_exposed)}
        sub={t("sense.kpi.floodSub", { km2: nf(totals.flooded_km2) })}
      />
      <Kpi
        label={t("sense.kpi.landslide")}
        value={nf(totals.landslide_exposed)}
        sub={t("sense.kpi.landslideSub")}
      />
      <Kpi
        label={t("sense.kpi.losses")}
        value={hasLosses ? nf((totals.deaths ?? 0) + (totals.missing ?? 0)) : "—"}
        sub={
          hasLosses
            ? t("sense.kpi.lossesSub", { affected: nf(totals.affected ?? 0) })
            : t("sense.kpi.lossesNone")
        }
      />
      <Kpi
        label={t("sense.kpi.roads")}
        value={roads ? `${nf(roads.closedKm)} km` : "—"}
        sub={roads ? t("sense.kpi.roadsClosed", { km: nf(roads.totalKm) }) : ""}
      />
    </dl>
  );
}
