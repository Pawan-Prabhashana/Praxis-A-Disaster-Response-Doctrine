import "maplibre-gl/dist/maplibre-gl.css";

import maplibregl from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { type RankedDistrict, formatChance } from "@/features/risk/logic";
import { basemapStyle } from "@/features/sense/map/basemap";
import { readMapColors, withAlpha } from "@/features/sense/mapColors";
import type { Tier } from "@/lib/api";
import { districtLabel, useDistrictShapes } from "@/lib/districts";
import type { Theme } from "@/store/ui";

const SRI_LANKA: maplibregl.LngLatBoundsLike = [
  [79.45, 5.85],
  [82.0, 9.9],
];
const FILL_OPACITY: Record<Tier, number> = { low: 0.35, elevated: 0.62, high: 0.72, extreme: 0.8 };

interface RiskMapProps {
  theme: Theme;
  ranked: RankedDistrict[];
  selected: string | null;
  onSelect: (pcode: string) => void;
}

/** Districts shaded by risk tier. Mount with `key={theme}` so the basemap follows the theme. */
export function RiskMap({ theme, ranked, selected, onSelect }: RiskMapProps) {
  const { t, i18n } = useTranslation();
  const container = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const [ready, setReady] = useState(false);
  const [hover, setHover] = useState<{ x: number; y: number; pcode: string } | null>(null);
  const shapes = useDistrictShapes();

  const byPcode = useMemo(() => new Map(ranked.map((r) => [r.outlook.pcode, r])), [ranked]);
  const names = useMemo(
    () =>
      new Map(
        (shapes.data?.features ?? []).map((f) => [
          f.properties.pcode,
          districtLabel(f.properties, i18n.language),
        ]),
      ),
    [shapes.data, i18n.language],
  );

  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  // biome-ignore lint/correctness/useExhaustiveDependencies: the map is created once per mount
  useEffect(() => {
    if (!container.current) return;
    const map = new maplibregl.Map({
      container: container.current,
      style: basemapStyle(theme),
      bounds: SRI_LANKA,
      fitBoundsOptions: { padding: 12 },
      attributionControl: { compact: true },
      cooperativeGestures: window.matchMedia("(pointer: coarse)").matches,
    });
    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");

    map.on("load", () => {
      const colors = readMapColors();
      const tier = (get: (tier: Tier) => string | number): maplibregl.ExpressionSpecification => [
        "match",
        ["coalesce", ["feature-state", "tier"], "low"],
        "extreme",
        get("extreme"),
        "high",
        get("high"),
        "elevated",
        get("elevated"),
        get("low"),
      ];
      map.addSource("districts", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
        promoteId: "pcode",
      });
      // Keep place names readable: draw the fill under the basemap's labels.
      const firstLabel = map.getStyle().layers.find((l) => l.type === "symbol")?.id;
      map.addLayer(
        {
          id: "risk-fill",
          type: "fill",
          source: "districts",
          paint: {
            "fill-color": tier((v) => colors[`tier-${v}`]),
            "fill-opacity": tier((v) => FILL_OPACITY[v]),
          },
        },
        firstLabel,
      );
      map.addLayer(
        {
          id: "risk-line",
          type: "line",
          source: "districts",
          paint: { "line-color": withAlpha(colors, "background", 0.9), "line-width": 1 },
        },
        firstLabel,
      );
      map.addLayer(
        {
          id: "risk-selected",
          type: "line",
          source: "districts",
          filter: ["==", ["get", "pcode"], ""],
          paint: { "line-color": colors.foreground, "line-width": 2.5 },
        },
        firstLabel,
      );
      setReady(true);
    });

    map.on("mousemove", "risk-fill", (e) => {
      const pcode = e.features?.[0]?.properties.pcode as string | undefined;
      map.getCanvas().style.cursor = pcode ? "pointer" : "";
      setHover(pcode ? { x: e.point.x, y: e.point.y, pcode } : null);
    });
    map.on("mouseleave", "risk-fill", () => {
      map.getCanvas().style.cursor = "";
      setHover(null);
    });
    map.on("click", "risk-fill", (e) => {
      const pcode = e.features?.[0]?.properties.pcode as string | undefined;
      if (pcode) onSelectRef.current(pcode);
    });

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (!ready || !shapes.data) return;
    const source = mapRef.current?.getSource("districts") as maplibregl.GeoJSONSource | undefined;
    source?.setData(shapes.data as GeoJSON.FeatureCollection);
  }, [ready, shapes.data]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !shapes.data) return;
    for (const { outlook, risk } of ranked) {
      map.setFeatureState({ source: "districts", id: outlook.pcode }, { tier: risk.tier });
    }
  }, [ready, shapes.data, ranked]);

  useEffect(() => {
    if (ready) mapRef.current?.setFilter("risk-selected", ["==", ["get", "pcode"], selected ?? ""]);
  }, [ready, selected]);

  const hovered = hover ? byPcode.get(hover.pcode) : undefined;

  return (
    <div className="relative h-full w-full">
      <div ref={container} className="h-full w-full" aria-label={t("risk.mapLabel")} />
      {hover && hovered && (
        <div
          className="pointer-events-none absolute z-10 w-44 rounded-md border border-border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-e3"
          style={{
            left: Math.min(hover.x + 14, (container.current?.clientWidth ?? 400) - 184),
            top: Math.max(hover.y - 64, 8),
          }}
        >
          <div className="font-semibold">{names.get(hover.pcode) ?? hovered.outlook.name}</div>
          <div className="mt-0.5 text-muted-foreground">
            {t(`risk.tier.${hovered.risk.tier}`)}, {t(`risk.hazard.${hovered.risk.hazard}`)}{" "}
            {formatChance(hovered.risk.probability)}
          </div>
          <div className="text-muted-foreground">
            {t("risk.rainShort", { mm: Math.round(hovered.day.rain_mm) })}
          </div>
        </div>
      )}
    </div>
  );
}
