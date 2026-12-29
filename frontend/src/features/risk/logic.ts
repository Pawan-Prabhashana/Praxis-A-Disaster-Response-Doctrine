import type { DistrictDay, DistrictOutlook, Hazard, Tier } from "@/lib/api";

export type HazardFilter = "worst" | Hazard;

export const TIERS: readonly Tier[] = ["low", "elevated", "high", "extreme"];

export const tierRank = (tier: Tier): number => TIERS.indexOf(tier);

export interface DayRisk {
  hazard: Hazard;
  tier: Tier;
  probability: number;
}

/** One district's risk on one day. "worst" takes the higher tier, then the higher chance. */
export function dayRisk(day: DistrictDay, filter: HazardFilter): DayRisk {
  const of = (hazard: Hazard): DayRisk => ({
    hazard,
    tier: day[hazard].tier,
    probability: day[hazard].probability,
  });
  if (filter !== "worst") return of(filter);
  const flood = of("flood");
  const landslide = of("landslide");
  const gap = tierRank(landslide.tier) - tierRank(flood.tier);
  return gap > 0 || (gap === 0 && landslide.probability > flood.probability) ? landslide : flood;
}

export interface RankedDistrict {
  outlook: DistrictOutlook;
  day: DistrictDay;
  risk: DayRisk;
}

export function rankDistricts(
  districts: DistrictOutlook[],
  dayIndex: number,
  filter: HazardFilter,
): RankedDistrict[] {
  return districts
    .flatMap((outlook) => {
      const day = outlook.days[dayIndex];
      return day ? [{ outlook, day, risk: dayRisk(day, filter) }] : [];
    })
    .sort(
      (a, b) =>
        tierRank(b.risk.tier) - tierRank(a.risk.tier) || b.risk.probability - a.risk.probability,
    );
}

/** Districts per tier on each day, for the day picker. */
export function tierCounts(
  districts: DistrictOutlook[],
  dayIndex: number,
  filter: HazardFilter,
): Record<Tier, number> {
  const counts: Record<Tier, number> = { low: 0, elevated: 0, high: 0, extreme: 0 };
  for (const { risk } of rankDistricts(districts, dayIndex, filter)) counts[risk.tier] += 1;
  return counts;
}

/** The day to open on: most severe tier first, then the highest single probability. */
export function peakDayIndex(districts: DistrictOutlook[], filter: HazardFilter): number {
  let best = 0;
  let bestKey = Number.NEGATIVE_INFINITY;
  const days = districts[0]?.days.length ?? 0;
  for (let i = 0; i < days; i++) {
    const top = rankDistricts(districts, i, filter)[0];
    const key = top ? tierRank(top.risk.tier) * 10 + top.risk.probability : 0;
    if (key > bestKey) {
      best = i;
      bestKey = key;
    }
  }
  return best;
}

export function formatChance(p: number): string {
  if (p > 0 && p < 0.01) return "<1%";
  return `${Math.round(p * 100)}%`;
}

const LOCALE: Record<string, string> = { en: "en-GB", si: "si-LK", ta: "ta-LK" };

/** Format an ISO calendar date without shifting it into the viewer's time zone. */
export function formatDay(
  iso: string,
  language: string,
  options: Intl.DateTimeFormatOptions = { weekday: "short", day: "numeric", month: "short" },
): string {
  return new Intl.DateTimeFormat(LOCALE[language] ?? "en-GB", {
    ...options,
    timeZone: "UTC",
  }).format(new Date(`${iso.slice(0, 10)}T00:00:00Z`));
}
