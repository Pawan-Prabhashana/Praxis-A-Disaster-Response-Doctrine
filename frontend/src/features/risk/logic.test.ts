import { describe, expect, it } from "vitest";

import {
  dayRisk,
  formatChance,
  formatDay,
  peakDayIndex,
  rankDistricts,
  tierCounts,
} from "@/features/risk/logic";
import type { DistrictDay, DistrictOutlook, Tier } from "@/lib/api";

type Cell = [number, Tier];
const day = (date: string, flood: Cell, landslide: Cell): DistrictDay => ({
  date,
  rain_mm: 10,
  rain_low: null,
  rain_high: null,
  flood: { probability: flood[0], tier: flood[1], low: null, high: null },
  landslide: { probability: landslide[0], tier: landslide[1], low: null, high: null },
});
const district = (pcode: string, days: DistrictDay[]): DistrictOutlook => ({
  pcode,
  name: pcode,
  tier: "low",
  leading_hazard: "flood",
  peak_date: days[0]?.date ?? "",
  peak_probability: 0,
  drivers: [],
  days,
});

const DISTRICTS = [
  district("LK11", [
    day("2025-11-26", [0.2, "high"], [0.001, "low"]),
    day("2025-11-27", [0.25, "high"], [0.001, "low"]),
  ]),
  district("LK23", [
    day("2025-11-26", [0.03, "low"], [0.03, "elevated"]),
    day("2025-11-27", [0.05, "low"], [0.09, "extreme"]),
  ]),
];

describe("dayRisk", () => {
  it("leads with the higher tier even when its probability is lower", () => {
    // Landslides are rarer, so an extreme landslide chance can be a small number.
    const d = day("2025-11-27", [0.12, "elevated"], [0.08, "extreme"]);
    expect(dayRisk(d, "worst").hazard).toBe("landslide");
    expect(dayRisk(d, "flood")).toEqual({ hazard: "flood", tier: "elevated", probability: 0.12 });
  });
});

describe("rankDistricts", () => {
  it("orders by tier, then probability, for the chosen day", () => {
    const order = (i: number) => rankDistricts(DISTRICTS, i, "worst").map((r) => r.outlook.pcode);
    expect(order(0)).toEqual(["LK11", "LK23"]);
    expect(order(1)).toEqual(["LK23", "LK11"]);
  });

  it("follows the hazard filter", () => {
    expect(rankDistricts(DISTRICTS, 1, "flood")[0]?.outlook.pcode).toBe("LK11");
  });
});

it("counts districts per tier", () => {
  expect(tierCounts(DISTRICTS, 1, "worst")).toEqual({ low: 0, elevated: 0, high: 1, extreme: 1 });
});

it("opens on the most severe day", () => {
  expect(peakDayIndex(DISTRICTS, "worst")).toBe(1);
  expect(peakDayIndex([], "worst")).toBe(0);
});

it("never shows a small chance as zero", () => {
  expect(formatChance(0.004)).toBe("<1%");
  expect(formatChance(0.541)).toBe("54%");
  expect(formatChance(0)).toBe("0%");
});

it("keeps the calendar date whatever the viewer's time zone", () => {
  expect(formatDay("2025-11-27", "en", { day: "numeric", month: "short" })).toBe("27 Nov");
});
