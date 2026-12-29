import { describe, expect, it } from "vitest";

import { featureLengthKm, roadLengths } from "@/features/sense/kpis";
import type { GeoFeature, RoadProps } from "@/lib/api";

const road = (to: number, closed = false): GeoFeature<RoadProps> => ({
  type: "Feature",
  geometry: {
    type: "LineString",
    coordinates: [
      [80, 0],
      [to, 0],
    ],
  },
  properties: { closed } as RoadProps,
});

describe("featureLengthKm", () => {
  it("measures one degree at the equator as roughly 111 km", () => {
    expect(featureLengthKm(road(81))).toBeCloseTo(111.2, 0);
  });
});

describe("roadLengths", () => {
  it("adds up all roads and the closed ones separately", () => {
    const { totalKm, closedKm } = roadLengths({
      type: "FeatureCollection",
      features: [road(80.5), road(80.5, true)],
    });
    expect(totalKm).toBeCloseTo(111.2, 0);
    expect(closedKm).toBeCloseTo(55.6, 0);
  });

  it("is zero while the layer loads", () => {
    expect(roadLengths(undefined)).toEqual({ totalKm: 0, closedKm: 0 });
  });
});
