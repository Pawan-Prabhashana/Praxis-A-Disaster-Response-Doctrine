import type { GeoFeature, GeoFeatureCollection, RoadProps } from "@/lib/api";

const EARTH_RADIUS_KM = 6371;
const toRad = (deg: number): number => (deg * Math.PI) / 180;

function haversineKm(a: [number, number], b: [number, number]): number {
  const dLat = toRad(b[1] - a[1]);
  const dLon = toRad(b[0] - a[0]);
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.sin(dLon / 2) ** 2 * Math.cos(toRad(a[1])) * Math.cos(toRad(b[1]));
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.sqrt(h));
}

/** Length in km of a LineString or MultiLineString road. */
export function featureLengthKm(feature: GeoFeature<RoadProps>): number {
  const { type, coordinates } = feature.geometry;
  const lines: number[][][] =
    type === "MultiLineString"
      ? (coordinates as number[][][])
      : type === "LineString"
        ? [coordinates as number[][]]
        : [];
  let total = 0;
  for (const line of lines) {
    for (let i = 1; i < line.length; i++) {
      const prev = line[i - 1];
      const cur = line[i];
      if (prev && cur) {
        total += haversineKm([prev[0] ?? 0, prev[1] ?? 0], [cur[0] ?? 0, cur[1] ?? 0]);
      }
    }
  }
  return total;
}

export interface RoadLengths {
  totalKm: number;
  closedKm: number;
}

export function roadLengths(roads: GeoFeatureCollection<RoadProps> | undefined): RoadLengths {
  let totalKm = 0;
  let closedKm = 0;
  for (const road of roads?.features ?? []) {
    const km = featureLengthKm(road);
    totalKm += km;
    if (road.properties.closed) closedKm += km;
  }
  return { totalKm, closedKm };
}
