import { Loader2, Search } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  CartesianGrid,
  ComposedChart,
  LabelList,
  Line,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Button } from "@/components/ui/button";
import { NumberField } from "@/features/decide/builder/PlaybookBuilder";
import { useOptimize } from "@/features/decide/hooks";
import { useDecideStore } from "@/features/decide/store";
import type { OptimizeResult, PlanBudget, StrategyOption } from "@/lib/api";
import { useDistrictNameByEnglish } from "@/lib/districts";
import { cn } from "@/lib/utils";

const DEFAULT_BUDGET: PlanBudget = {
  response_teams: 200,
  boats: 80,
  shelters: 300,
  priority_districts: 8,
};
const SEED = 2026;
const TICK = { fontSize: 11, fill: "hsl(var(--muted-foreground))" };

export function OptimizePanel({ slug }: { slug: string }) {
  const { t } = useTranslation();
  const [budget, setBudget] = useState(DEFAULT_BUDGET);
  const [target, setTarget] = useState(60);
  const search = useOptimize(slug);
  const set = (patch: Partial<PlanBudget>) => setBudget((b) => ({ ...b, ...patch }));

  return (
    <div className="flex flex-col gap-3 lg:h-full lg:min-h-0 lg:flex-row">
      <form
        className="flex shrink-0 flex-col gap-3 overflow-y-auto rounded-lg border border-border bg-surface p-4 lg:w-72"
        onSubmit={(e) => {
          e.preventDefault();
          search.mutate({ budget, target_score: target, seed: SEED });
        }}
      >
        <div>
          <h2 className="text-sm font-semibold text-foreground">{t("decide.optimize.title")}</h2>
          <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
            {t("decide.optimize.intro")}
          </p>
        </div>
        <NumberField
          label={t("decide.teams")}
          value={budget.response_teams}
          onChange={(v) => set({ response_teams: v })}
          min={1}
          max={5000}
        />
        <NumberField
          label={t("decide.boats")}
          value={budget.boats}
          onChange={(v) => set({ boats: v })}
          max={2000}
        />
        <NumberField
          label={t("decide.optimize.shelters")}
          value={budget.shelters}
          onChange={(v) => set({ shelters: v })}
          min={1}
          max={500}
        />
        <NumberField
          label={t("decide.optimize.districts")}
          value={budget.priority_districts}
          onChange={(v) => set({ priority_districts: v })}
          min={1}
          max={25}
        />
        <NumberField
          label={t("decide.optimize.target")}
          value={target}
          onChange={setTarget}
          max={100}
        />
        <Button type="submit" disabled={search.isPending}>
          {search.isPending ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Search className="h-4 w-4" />
          )}
          {search.isPending ? t("decide.optimize.running") : t("decide.optimize.run")}
        </Button>
        {search.isError && <p className="text-xs text-signal-crit">{t("decide.optimize.error")}</p>}
      </form>

      <div className="min-w-0 flex-1 overflow-y-auto rounded-lg border border-border bg-surface p-4">
        {search.data ? (
          <Results
            result={search.data}
            target={search.variables?.target_score ?? target}
            stale={search.isPending}
          />
        ) : (
          <p className="flex h-full min-h-40 items-center justify-center text-center text-sm text-muted-foreground">
            {search.isPending ? t("decide.optimize.running") : t("decide.optimize.empty")}
          </p>
        )}
      </div>
    </div>
  );
}

function Results({
  result,
  target,
  stale,
}: {
  result: OptimizeResult;
  target: number;
  stale: boolean;
}) {
  const { t } = useTranslation();
  const openDraft = useDecideStore((s) => s.openDraft);
  const district = useDistrictNameByEnglish();

  const label = (o: StrategyOption, i: number) =>
    o.role === "alternative"
      ? `${t("decide.optimize.role.alternative")} ${i + 1}`
      : t(`decide.optimize.role.${o.role}`);
  const options = [...result.options].sort((a, b) => a.effort - b.effort);
  const rows = [
    ...options.map((o, i) => ({ option: o, name: label(o, i), baseline: false })),
    { option: result.baseline, name: t("decide.optimize.baseline"), baseline: true },
  ];
  const point = (r: (typeof rows)[number]) => ({
    effort: Math.round(r.option.effort * 100),
    worst: r.option.worst_plausible,
    name: r.name,
    label: r.option.role === "alternative" && !r.baseline ? "" : r.name,
  });
  const found = rows.filter((r) => !r.baseline).map(point);
  const baseline = rows.filter((r) => r.baseline).map(point);

  return (
    <div className={cn("flex flex-col gap-5 transition-opacity", stale && "opacity-50")}>
      <figure>
        <figcaption className="text-sm font-semibold text-foreground">
          {t("decide.optimize.chartTitle")}
        </figcaption>
        <div className="mt-2 h-64">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart margin={{ top: 20, right: 56, bottom: 24, left: 0 }}>
              <CartesianGrid stroke="hsl(var(--border))" vertical={false} />
              <XAxis
                type="number"
                dataKey="effort"
                domain={[0, 100]}
                ticks={[0, 25, 50, 75, 100]}
                tick={TICK}
                tickLine={false}
                axisLine={false}
                tickFormatter={(v: number) => `${v}%`}
                label={{
                  value: t("decide.optimize.effort"),
                  position: "bottom",
                  offset: 4,
                  ...TICK,
                }}
              />
              <YAxis
                type="number"
                dataKey="worst"
                domain={[0, (max: number) => Math.min(100, Math.ceil((max + 5) / 20) * 20)]}
                tick={TICK}
                tickLine={false}
                axisLine={false}
                width={40}
              />
              <Tooltip
                cursor={false}
                content={({ payload }) => {
                  const p = payload?.[0]?.payload as ReturnType<typeof point> | undefined;
                  return p ? (
                    <div className="rounded-md border border-border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-e3">
                      <div className="font-semibold">{p.name}</div>
                      <div>
                        {t("decide.optimize.worstShort")} {p.worst.toFixed(1)}
                      </div>
                      <div>
                        {t("decide.optimize.effort")} {p.effort}%
                      </div>
                    </div>
                  ) : null;
                }}
              />
              <Line
                data={found}
                dataKey="worst"
                stroke="hsl(var(--primary))"
                strokeWidth={2}
                dot={false}
                activeDot={false}
                isAnimationActive={false}
              />
              <Scatter
                data={found}
                dataKey="worst"
                fill="hsl(var(--primary))"
                stroke="hsl(var(--surface))"
                strokeWidth={2}
                isAnimationActive={false}
              >
                <LabelList dataKey="label" position="top" offset={10} width={160} {...TICK} />
              </Scatter>
              <Scatter
                data={baseline}
                dataKey="worst"
                fill="hsl(var(--muted-foreground))"
                stroke="hsl(var(--surface))"
                strokeWidth={2}
                shape="square"
                isAnimationActive={false}
              >
                <LabelList dataKey="label" position="bottom" offset={10} width={160} {...TICK} />
              </Scatter>
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </figure>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="text-2xs text-muted-foreground">
            <tr className="border-b border-border">
              <th className="py-2 pr-3 font-medium">{t("decide.optimize.plan")}</th>
              <th className="py-2 pr-3 text-right font-medium">
                {t("decide.optimize.worstShort")}
              </th>
              <th className="py-2 pr-3 text-right font-medium">{t("decide.optimize.median")}</th>
              <th className="py-2 pr-3 text-right font-medium">
                {t("decide.optimize.meets", { target })}
              </th>
              <th className="py-2 pr-3 text-right font-medium">{t("decide.optimize.commit")}</th>
              <th className="py-2" />
            </tr>
          </thead>
          <tbody>
            {rows.map(({ option: o, name, baseline: isBaseline }) => (
              <tr key={name} className="border-b border-border/60 align-top last:border-0">
                <td className="min-w-48 py-2.5 pr-3">
                  <div className="font-medium text-foreground">{name}</div>
                  <div className="text-2xs text-muted-foreground">
                    {o.districts.map((d) => district(d)).join(", ")}
                  </div>
                </td>
                <td className="py-2.5 pr-3 text-right font-mono font-semibold text-foreground">
                  {o.worst_plausible.toFixed(1)}
                </td>
                <td className="py-2.5 pr-3 text-right font-mono">{o.median.toFixed(1)}</td>
                <td className="py-2.5 pr-3 text-right font-mono">
                  {Math.round(o.probability_meets_target * 100)}%
                </td>
                <td className="whitespace-nowrap py-2.5 pr-3 text-right font-mono">
                  {o.levers.resources.response_teams}, {o.levers.resources.boats},{" "}
                  {o.levers.activated_shelter_ids.length}
                </td>
                <td className="py-1.5 text-right">
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() =>
                      openDraft({
                        name: isBaseline ? "" : name,
                        description: "",
                        levers: o.levers,
                      })
                    }
                  >
                    {t("decide.optimize.load")}
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="flex max-w-3xl flex-col gap-1 text-2xs text-muted-foreground">
        <p>
          {t("decide.optimize.meta", {
            plans: result.plans_evaluated.toLocaleString(),
            samples: result.samples_per_plan,
            fresh: result.verification_samples.toLocaleString(),
            seed: result.seed,
          })}
        </p>
        <p>{t("decide.optimize.note")}</p>
      </div>
    </div>
  );
}
