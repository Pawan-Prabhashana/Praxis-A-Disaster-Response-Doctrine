import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Skeleton } from "@/components/ui/skeleton";
import { useModelCard } from "@/features/risk/hooks";
import type { CandidateKey, Hazard, HazardEvaluation } from "@/lib/api";
import { cn } from "@/lib/utils";

const CANDIDATES: readonly CandidateKey[] = ["climatology", "rain_threshold", "logistic", "trees"];
const HAZARDS: readonly Hazard[] = ["flood", "landslide"];
const BUDGET = 0.01;
const TICK = { fontSize: 11, fill: "hsl(var(--muted-foreground))" };
const LOG_TICKS = [0.001, 0.01, 0.1, 1];
const pct = (v: number, digits = 0) => `${(v * 100).toFixed(digits)}%`;

/** Validation results, shown next to the simple rule the model has to beat. */
export function ModelEvidence() {
  const { t } = useTranslation();
  const { data } = useModelCard();
  const [hazard, setHazard] = useState<Hazard>("landslide");
  if (!data) return <Skeleton className="h-80 w-full" />;
  const e = data.evaluation[hazard];

  return (
    <section className="rounded-lg border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-sm font-semibold text-foreground">{t("risk.model.title")}</h2>
        <div className="flex rounded-md border border-border p-0.5">
          {HAZARDS.map((h) => (
            <button
              key={h}
              type="button"
              aria-pressed={h === hazard}
              onClick={() => setHazard(h)}
              className={cn(
                "rounded px-3 py-1 text-xs font-medium transition-colors",
                h === hazard ? "bg-accent text-foreground" : "text-muted-foreground",
              )}
            >
              {t(`risk.hazard.${h}`)}
            </button>
          ))}
        </div>
      </div>
      <p className="mt-1 max-w-3xl text-xs text-muted-foreground">
        {t("risk.model.intro", {
          from: data.trained_on[0],
          to: data.trained_on[1],
          days: e.district_days.toLocaleString(),
          positives: e.positives.toLocaleString(),
        })}
      </p>

      <div className="mt-5 grid gap-6 lg:grid-cols-3">
        <Skill e={e} hazard={hazard} />
        <Reliability e={e} hazard={hazard} />
        <AlertBudget e={e} />
      </div>

      <details className="mt-5 text-xs text-muted-foreground">
        <summary className="cursor-pointer font-medium text-foreground">
          {t("risk.model.limitations")}
        </summary>
        <ul className="mt-2 flex max-w-3xl list-disc flex-col gap-1.5 pl-5">
          {data.limitations.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      </details>
    </section>
  );
}

function Skill({ e, hazard }: { e: HazardEvaluation; hazard: Hazard }) {
  const { t } = useTranslation();
  const max = Math.max(...CANDIDATES.map((c) => e.candidates[c].average_precision));
  const chosen = hazard === "flood" ? "bg-hazard-flood" : "bg-hazard-landslide";
  return (
    <figure className="min-w-0">
      <figcaption className="text-xs font-medium text-foreground">
        {t("risk.model.skillTitle")}
      </figcaption>
      <ul className="mt-3 flex flex-col gap-3">
        {CANDIDATES.map((c) => (
          <li key={c}>
            <div className="flex justify-between text-xs">
              <span
                className={c === e.chosen ? "font-semibold text-foreground" : "text-foreground"}
              >
                {t(`risk.model.candidate.${c}`)}
              </span>
              <span className="font-mono text-muted-foreground">
                {e.candidates[c].average_precision.toFixed(3)}
              </span>
            </div>
            <div
              className={cn(
                "mt-1 h-2.5 rounded-r",
                c === e.chosen ? chosen : "bg-muted-foreground/40",
              )}
              style={{ width: `${(e.candidates[c].average_precision / max) * 100}%` }}
            />
          </li>
        ))}
      </ul>
      <p className="mt-3 text-2xs text-muted-foreground">
        {t("risk.model.skillNote", {
          lift: Math.round(e.lift_over_chance),
          gain: e.gain_over_rain_threshold.gain.toFixed(3),
          low: e.gain_over_rain_threshold.ci_low.toFixed(3),
          high: e.gain_over_rain_threshold.ci_high.toFixed(3),
        })}
      </p>
    </figure>
  );
}

function Reliability({ e, hazard }: { e: HazardEvaluation; hazard: Hazard }) {
  const { t } = useTranslation();
  const color = `hsl(var(--hazard-${hazard}))`;
  const data = e.reliability.filter((r) => r.forecast > 0 && r.observed > 0);
  const axis = {
    type: "number" as const,
    scale: "log" as const,
    domain: [0.0005, 1] as [number, number],
    ticks: LOG_TICKS,
    tick: TICK,
    tickLine: false,
    axisLine: false,
    allowDataOverflow: true,
    tickFormatter: (v: number) => pct(v, v < 0.01 ? 1 : 0),
  };
  return (
    <figure className="min-w-0">
      <figcaption className="text-xs font-medium text-foreground">
        {t("risk.model.reliabilityTitle")}
      </figcaption>
      <div className="mt-2 h-44">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -8 }}>
            <CartesianGrid stroke="hsl(var(--border))" />
            <XAxis dataKey="forecast" {...axis} />
            <YAxis dataKey="observed" width={48} {...axis} />
            <ReferenceLine
              segment={[
                { x: 0.0005, y: 0.0005 },
                { x: 1, y: 1 },
              ]}
              stroke="hsl(var(--muted-foreground))"
              strokeDasharray="6 4"
              strokeWidth={1.5}
            />
            <Tooltip
              contentStyle={{
                background: "hsl(var(--popover))",
                border: "1px solid hsl(var(--border))",
                borderRadius: 8,
                fontSize: 12,
                color: "hsl(var(--popover-foreground))",
              }}
              labelFormatter={(v) => t("risk.model.forecast", { value: pct(Number(v), 1) })}
              formatter={(v) => [pct(Number(v), 1), t("risk.model.observed")]}
            />
            <Line
              dataKey="observed"
              stroke={color}
              strokeWidth={2}
              dot={{ r: 4, fill: color, stroke: "hsl(var(--surface))", strokeWidth: 2 }}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="mt-1 text-2xs text-muted-foreground">
        {t("risk.model.reliabilityNote")}{" "}
        {t("risk.model.lastPoint", { count: data[data.length - 1]?.count ?? 0 })}
      </p>
    </figure>
  );
}

function AlertBudget({ e }: { e: HazardEvaluation }) {
  const { t } = useTranslation();
  const row = e.alert_budget.find((r) => r.budget === BUDGET) ?? e.alert_budget[0];
  if (!row) return null;
  const rows = [
    ["hits", row.hit_rate, row.baseline_hit_rate],
    ["impacts", row.impacts_caught, row.baseline_impacts_caught],
    ["deaths", row.deaths_caught, row.baseline_deaths_caught],
  ] as const;
  return (
    <div className="min-w-0">
      <h3 className="text-xs font-medium text-foreground">
        {t("risk.model.budgetTitle", { days: row.alerts_per_district_year.toFixed(1) })}
      </h3>
      <table className="mt-3 w-full text-left text-xs">
        <thead className="text-2xs text-muted-foreground">
          <tr className="border-b border-border">
            <th className="py-1.5 pr-2 font-medium" />
            <th className="py-1.5 pr-2 text-right font-medium">{t("risk.model.ours")}</th>
            <th className="py-1.5 text-right font-medium">{t("risk.model.rule")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([key, ours, rule]) => (
            <tr key={key} className="border-b border-border/60 last:border-0">
              <td className="py-2 pr-2 text-muted-foreground">{t(`risk.model.budget.${key}`)}</td>
              <td className="py-2 pr-2 text-right font-mono font-semibold text-foreground">
                {pct(ours)}
              </td>
              <td className="py-2 text-right font-mono text-muted-foreground">{pct(rule)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-2xs text-muted-foreground">{t("risk.model.budgetNote")}</p>
    </div>
  );
}
