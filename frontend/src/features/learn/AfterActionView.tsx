import { AlertTriangle, GitCompareArrows, Info, ShieldCheck, Target } from "lucide-react";
import { useMemo } from "react";
import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/badge";
import { MapBoundary } from "@/components/ui/map-boundary";
import { LearnMap } from "@/features/learn/LearnMap";
import { RankScatter } from "@/features/learn/RankScatter";
import type { AfterAction, AlignmentMeasure, DistrictComparison, LessonSeverity } from "@/lib/api";
import { useDistrictName } from "@/lib/districts";
import { useUiStore } from "@/store/ui";

const num = (v: number) => Math.round(v).toLocaleString();

const SEVERITY_VARIANT: Record<LessonSeverity, "crit" | "warn" | "info"> = {
  crit: "crit",
  warn: "warn",
  info: "info",
};
const ALIGN_VARIANT: Record<string, "ok" | "warn" | "crit" | "info"> = {
  strong: "ok",
  moderate: "info",
  weak: "warn",
  inverted: "crit",
};

interface AfterActionViewProps {
  aa: AfterAction;
  bbox: [number, number, number, number] | null;
}

export function AfterActionView({ aa, bbox }: AfterActionViewProps) {
  const { t } = useTranslation();
  const theme = useUiStore((s) => s.theme);
  const name = useDistrictName();
  const { result, lessons } = aa;

  const impactByPcode = useMemo(
    () => Object.fromEntries(result.districts.map((d) => [d.pcode, d.impact_score])),
    [result.districts],
  );
  const priorityPcodes = useMemo(
    () => result.districts.filter((d) => d.is_priority).map((d) => d.pcode),
    [result.districts],
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-start gap-2 rounded-md border border-signal-info/30 bg-signal-info/10 px-3 py-2 text-2xs text-foreground">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-signal-info" />
        <span>
          {t("learn.framing", { year: result.event_year ?? "—" })}{" "}
          {result.outcome_source && t("learn.source", { source: result.outcome_source })}
        </span>
      </div>

      <StrategyImpactCallout aa={aa} />

      <AlignmentCallout aa={aa} />

      {/* Map + assessment. */}
      <div className="grid gap-3 lg:grid-cols-2">
        <div className="overflow-hidden rounded-lg border border-border" style={{ minHeight: 260 }}>
          <div className="h-64">
            <MapBoundary>
              <LearnMap
                slug={result.scenario_slug}
                theme={theme}
                bbox={bbox}
                impactByPcode={impactByPcode}
                priorityPcodes={priorityPcodes}
              />
            </MapBoundary>
          </div>
          <p className="border-t border-border px-3 py-1.5 text-2xs text-muted-foreground">
            {t("learn.mapCaption")}
          </p>
        </div>
        <div className="rounded-lg border border-border p-3">
          <div className="mb-1.5 flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-signal-info" />
            <h3 className="text-sm font-semibold text-foreground">{t("learn.assessment")}</h3>
            <Badge variant="outline">
              {lessons.generator === "llm" ? t("learn.aiNarrated") : t("learn.template")}
            </Badge>
          </div>
          <p className="text-sm leading-relaxed text-surface-foreground">{lessons.assessment}</p>
        </div>
      </div>

      {/* Predicted vs recorded ranking scatter. */}
      <div className="rounded-lg border border-border p-3">
        <div className="mb-1 flex items-center gap-2">
          <GitCompareArrows className="h-4 w-4 text-muted-foreground" />
          <h3 className="text-sm font-semibold text-foreground">{t("learn.rankTitle")}</h3>
        </div>
        <p className="mb-2 text-2xs text-muted-foreground">{t("learn.rankHint")}</p>
        <RankScatter districts={result.districts} />
      </div>

      {/* Recorded impact table. */}
      <RecordedImpactTable districts={result.districts} year={result.event_year} />

      {/* Blind spots. */}
      {result.blind_spots.length > 0 && (
        <div className="rounded-lg border border-signal-crit/30 bg-signal-crit/5 p-3">
          <div className="mb-1.5 flex items-center gap-2">
            <Target className="h-4 w-4 text-signal-crit" />
            <h3 className="text-sm font-semibold text-foreground">{t("learn.blindSpots")}</h3>
          </div>
          <ul className="flex flex-col gap-1 text-2xs text-muted-foreground">
            {result.blind_spots.map((d) => (
              <li key={d.pcode}>
                <span className="font-medium text-foreground">{name(d.pcode, d.name)}</span>:{" "}
                {t("learn.blindSpotDetail", {
                  deaths: num(d.deaths + (d.missing ?? 0)),
                  affected: num(d.affected),
                })}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Lessons. */}
      <div className="rounded-lg border border-border p-3">
        <h3 className="mb-2 text-sm font-semibold text-foreground">{t("learn.lessons")}</h3>
        <ul className="flex flex-col gap-2">
          {lessons.lessons.map((lesson) => (
            <li
              key={lesson.key}
              className="flex items-start gap-2 rounded-md border border-border bg-surface-raised p-2.5"
            >
              {lesson.severity === "crit" ? (
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-signal-crit" />
              ) : (
                <Info className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
              )}
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium text-foreground">{lesson.title}</span>
                  <Badge variant={SEVERITY_VARIANT[lesson.severity]}>{lesson.severity}</Badge>
                </div>
                <p className="mt-0.5 text-2xs text-muted-foreground">{lesson.detail}</p>
              </div>
            </li>
          ))}
        </ul>
      </div>

      <p className="text-2xs text-muted-foreground">
        {t("learn.provenanceFooter", {
          generator: lessons.generator === "llm" ? t("learn.aiNarrated") : t("learn.template"),
        })}
      </p>
    </div>
  );
}

function StrategyImpactCallout({ aa }: { aa: AfterAction }) {
  const { t } = useTranslation();
  const si = aa.result.strategy_impact;
  const variant = si.missed_high_impact > 0 ? "warn" : "ok";
  return (
    <div className="rounded-lg border border-primary/40 bg-primary/5 p-3">
      <div className="mb-1 flex items-center gap-2">
        <Target className="h-4 w-4 text-primary" />
        <h3 className="text-sm font-semibold text-foreground">{t("learn.strategyTitle")}</h3>
        <Badge variant={variant}>
          {t("learn.strategyCaptured", { pct: si.impact_captured_pct })}
        </Badge>
      </div>
      <p className="text-sm text-surface-foreground">
        {t("learn.strategySummary", {
          name: aa.result.playbook_name,
          pct: si.impact_captured_pct,
          top: si.top_impact_prioritised,
          k: si.top_k,
          missed: si.missed_high_impact,
        })}
      </p>
    </div>
  );
}

/** How well each risk estimate ranked the districts, on a -1 to 1 scale. */
function AlignmentCallout({ aa }: { aa: AfterAction }) {
  const { t } = useTranslation();
  const { alignment, flood_only_alignment: floodOnly } = aa.result;
  const rows: { key: string; label: string; measure: AlignmentMeasure; bar: string }[] = [
    ...(floodOnly
      ? [
          {
            key: "flood",
            label: t("learn.floodOnly"),
            measure: floodOnly,
            bar: "bg-muted-foreground/60",
          },
        ]
      : []),
    {
      key: "multi",
      label: floodOnly ? t("learn.multiHazard") : t("learn.colPredRank"),
      measure: alignment,
      bar: "bg-primary",
    },
  ];
  return (
    <div className="rounded-lg border border-border bg-surface-raised p-3">
      <h3 className="text-sm font-semibold text-foreground">{t("learn.modelCheckTitle")}</h3>
      <ul className="mt-3 flex max-w-2xl flex-col gap-2.5">
        {rows.map(({ key, label, measure, bar }) => (
          <li
            key={key}
            className="grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1 text-sm sm:grid-cols-[10rem_1fr_10rem]"
          >
            <span className="text-foreground">{label}</span>
            <span className="relative order-last col-span-2 h-3 sm:order-none sm:col-span-1">
              <span className="absolute inset-x-0 top-1/2 h-px bg-border" />
              <span className="absolute -inset-y-0.5 left-1/2 w-px bg-muted-foreground/60" />
              <span
                className={`absolute inset-y-0 ${bar} ${measure.spearman < 0 ? "right-1/2 rounded-l" : "left-1/2 rounded-r"}`}
                style={{ width: `${Math.abs(measure.spearman) * 50}%` }}
              />
            </span>
            <span className="flex items-center gap-2">
              <span className="w-12 text-right font-mono font-semibold text-foreground">
                {measure.spearman.toFixed(2)}
              </span>
              <Badge variant={ALIGN_VARIANT[measure.label] ?? "info"}>
                {t(`learn.alignLabel.${measure.label}`)}
              </Badge>
            </span>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-muted-foreground">
        {t("learn.modelCheckSummary", { overlap: alignment.top_k_overlap, k: alignment.top_k })}{" "}
        {t("learn.modelCheckNote")}
      </p>
    </div>
  );
}

function RecordedImpactTable({
  districts,
  year,
}: {
  districts: DistrictComparison[];
  year: number | null;
}) {
  const { t } = useTranslation();
  const name = useDistrictName();
  const rows = [...districts].sort((a, b) => a.impact_rank - b.impact_rank);
  return (
    <div className="overflow-hidden rounded-lg border border-border">
      <div className="flex items-center gap-2 border-b border-border bg-surface-raised px-3 py-2">
        <h3 className="text-sm font-semibold text-foreground">
          {t("learn.recordedTitle", { year: year ?? "—" })}
        </h3>
        <Badge variant="ok">{t("learn.realBadge")}</Badge>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-2xs">
          <thead className="text-muted-foreground">
            <tr>
              <th className="px-3 py-1.5 font-medium">{t("learn.colDistrict")}</th>
              <th className="px-3 py-1.5 text-right font-medium">{t("learn.colPredRank")}</th>
              <th className="px-3 py-1.5 text-right font-medium">{t("learn.colFloodRank")}</th>
              <th className="px-3 py-1.5 text-right font-medium">{t("learn.colDeaths")}</th>
              <th className="px-3 py-1.5 text-right font-medium">{t("learn.colMissing")}</th>
              <th className="px-3 py-1.5 text-right font-medium">{t("learn.colAffected")}</th>
              <th className="px-3 py-1.5 text-right font-medium">{t("learn.colHouses")}</th>
              <th className="px-3 py-1.5 text-right font-medium">{t("learn.colImpact")}</th>
              <th className="px-3 py-1.5 text-right font-medium">{t("learn.colImpactRank")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((d) => (
              <tr key={d.pcode} className="border-t border-border">
                <td className="px-3 py-1.5">
                  <span className="text-foreground">{name(d.pcode, d.name)}</span>
                  {d.under_prioritised && (
                    <span className="ml-1.5 text-signal-crit">{t("learn.underTag")}</span>
                  )}
                  {!d.is_priority && (
                    <span className="ml-1.5 text-muted-foreground">
                      {t("learn.notPriorityTag")}
                    </span>
                  )}
                </td>
                <td className="px-3 py-1.5 text-right font-mono text-muted-foreground">
                  #{d.predicted_rank}
                </td>
                <td className="px-3 py-1.5 text-right font-mono text-muted-foreground">
                  {d.flood_only_rank ? `#${d.flood_only_rank}` : "—"}
                </td>
                {d.has_data ? (
                  <>
                    <td className="px-3 py-1.5 text-right font-mono text-foreground">
                      {num(d.deaths)}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono text-foreground">
                      {num(d.missing ?? 0)}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono text-foreground">
                      {num(d.affected)}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono text-foreground">
                      {num(d.houses_destroyed)}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono text-foreground">
                      {d.impact_score.toFixed(1)}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono text-foreground">
                      #{d.impact_rank}
                    </td>
                  </>
                ) : (
                  <td className="px-3 py-1.5 text-muted-foreground" colSpan={6}>
                    {t("learn.noData")}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
