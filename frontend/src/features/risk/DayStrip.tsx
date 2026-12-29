import { Pause, Play } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { type HazardFilter, TIERS, formatDay, tierCounts } from "@/features/risk/logic";
import type { RiskOutlook, Tier } from "@/lib/api";
import { cn } from "@/lib/utils";

const FILL: Record<Tier, string> = {
  low: "bg-tier-low",
  elevated: "bg-tier-elevated",
  high: "bg-tier-high",
  extreme: "bg-tier-extreme",
};
const STEP_MS = 1100;

interface DayStripProps {
  outlook: RiskOutlook;
  filter: HazardFilter;
  index: number;
  onChange: (index: number) => void;
}

/** Day picker. Each day carries a small bar of how many districts sit in each tier. */
export function DayStrip({ outlook, filter, index, onChange }: DayStripProps) {
  const { t, i18n } = useTranslation();
  const [playing, setPlaying] = useState(false);
  const count = outlook.dates.length;

  useEffect(() => {
    if (!playing) return;
    const id = setTimeout(() => {
      if (index >= count - 1) setPlaying(false);
      else onChange(index + 1);
    }, STEP_MS);
    return () => clearTimeout(id);
  }, [playing, index, count, onChange]);

  const toggle = () => {
    if (!playing && index >= count - 1) onChange(0);
    setPlaying((p) => !p);
  };

  return (
    <div className="flex items-stretch gap-2">
      <button
        type="button"
        onClick={toggle}
        aria-label={playing ? t("risk.pause") : t("risk.play")}
        className="flex w-10 shrink-0 items-center justify-center rounded-md border border-border bg-surface-raised text-foreground transition-colors hover:bg-accent"
      >
        {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
      </button>
      <div className="flex min-w-0 flex-1 gap-1 overflow-x-auto">
        {outlook.dates.map((date, i) => {
          const counts = tierCounts(outlook.districts, i, filter);
          const active = i === index;
          return (
            <button
              key={date}
              type="button"
              aria-pressed={active}
              onClick={() => {
                setPlaying(false);
                onChange(i);
              }}
              title={TIERS.map((tier) => `${t(`risk.tier.${tier}`)}: ${counts[tier]}`).join(", ")}
              className={cn(
                "flex min-w-[3.6rem] flex-1 flex-col gap-1.5 rounded-md border px-2 py-1.5 text-left transition-colors",
                active
                  ? "border-foreground/60 bg-accent"
                  : "border-border bg-surface-raised hover:bg-accent/60",
              )}
            >
              <span className="flex flex-col leading-tight">
                <span className="text-2xs text-muted-foreground">
                  {formatDay(date, i18n.language, { weekday: "short" })}
                </span>
                <span className="whitespace-nowrap text-xs font-semibold text-foreground">
                  {formatDay(date, i18n.language, { day: "numeric", month: "short" })}
                </span>
              </span>
              <span className="flex h-1.5 w-full gap-px overflow-hidden rounded-full" aria-hidden>
                {[...TIERS]
                  .reverse()
                  .map((tier) =>
                    counts[tier] > 0 ? (
                      <span key={tier} className={FILL[tier]} style={{ flexGrow: counts[tier] }} />
                    ) : null,
                  )}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
