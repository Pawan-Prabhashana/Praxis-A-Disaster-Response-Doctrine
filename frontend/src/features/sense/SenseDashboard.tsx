import { AlertTriangle, Layers3, PanelRightOpen } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { MapBoundary } from "@/components/ui/map-boundary";
import {
  useAdminRegions,
  useHazardLayers,
  useIncidents,
  useRivers,
  useRoads,
  useScenarioDetail,
  useShelters,
} from "@/features/sense/hooks";
import { roadLengths } from "@/features/sense/kpis";
import type { LayerKey } from "@/features/sense/layers";
import { MapCanvas, type MapData } from "@/features/sense/map/MapCanvas";
import { ContextPanel } from "@/features/sense/panels/ContextPanel";
import { KpiStrip } from "@/features/sense/panels/KpiStrip";
import { LayerPanel } from "@/features/sense/panels/LayerPanel";
import { useSenseStore } from "@/features/sense/store";
import { cn } from "@/lib/utils";
import { useUiStore } from "@/store/ui";

export function SenseDashboard() {
  const { t } = useTranslation();
  const theme = useUiStore((s) => s.theme);
  const slug = useUiStore((s) => s.selectedScenarioSlug);

  const visibility = useSenseStore((s) => s.visibility);
  const toggleLayer = useSenseStore((s) => s.toggleLayer);
  const adminLevel = useSenseStore((s) => s.adminLevel);
  const setAdminLevel = useSenseStore((s) => s.setAdminLevel);
  const selected = useSenseStore((s) => s.selected);
  const select = useSenseStore((s) => s.select);
  const clearSelection = useSenseStore((s) => s.clearSelection);

  const detail = useScenarioDetail(slug);
  const adminChoropleth = useAdminRegions(slug, adminLevel);
  const hazards = useHazardLayers(slug);
  const shelters = useShelters(slug);
  const incidents = useIncidents(slug);
  const roads = useRoads(slug);
  const rivers = useRivers(slug);

  const { flood, landslide, observedLandslides } = useMemo(() => {
    const ofType = (type: string) => ({
      type: "FeatureCollection" as const,
      features: (hazards.data?.features ?? []).filter((f) => f.properties.layer_type === type),
    });
    return {
      flood: ofType("flood_extent"),
      landslide: ofType("landslide_susceptibility"),
      observedLandslides: ofType("landslide_observed"),
    };
  }, [hazards.data]);

  const mapData: MapData = {
    admin: adminChoropleth.data,
    flood,
    landslide,
    observedLandslides,
    roads: roads.data,
    shelters: shelters.data,
    incidents: incidents.data,
    rivers: rivers.data,
  };

  const counts: Partial<Record<LayerKey, number | undefined>> = {
    admin: adminChoropleth.data?.features.length,
    flood: hazards.data ? flood.features.length : undefined,
    landslide: hazards.data ? landslide.features.length : undefined,
    observedLandslides: hazards.data ? observedLandslides.features.length : undefined,
    roads: roads.data?.features.length,
    shelters: shelters.data?.features.length,
    incidents: incidents.data?.features.length,
    rivers: rivers.data?.features.length,
  };

  const lengths = useMemo(() => (roads.data ? roadLengths(roads.data) : null), [roads.data]);

  const bbox = useMemo<[number, number, number, number] | null>(() => {
    const b = detail.data?.bbox;
    return b ? [b.min_lon, b.min_lat, b.max_lon, b.max_lat] : null;
  }, [detail.data]);

  const [leftOpen, setLeftOpen] = useState(true);
  // Context panel starts open showing LIVE regional conditions; selecting a
  // feature swaps it to that feature's detail.
  const [rightOpen, setRightOpen] = useState(true);
  // A feature from the previous scenario must not stay open.
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs when the scenario changes
  useEffect(() => clearSelection(), [slug, clearSelection]);
  // Open the context panel automatically when a feature is selected.
  useEffect(() => {
    if (selected) setRightOpen(true);
  }, [selected]);

  if (!slug) {
    return (
      <div className="flex h-full items-center justify-center p-8 text-center text-muted-foreground">
        {t("sense.noScenario")}
      </div>
    );
  }

  if (detail.isError) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-4 p-8 text-center">
        <AlertTriangle className="h-8 w-8 text-signal-crit" />
        <p className="text-sm text-muted-foreground">{t("sense.loadError")}</p>
        <Button variant="secondary" onClick={() => detail.refetch()}>
          {t("common.retry")}
        </Button>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3 p-3 lg:h-full">
      <KpiStrip totals={detail.data?.summary} roads={lengths} />

      <div className="flex min-h-0 flex-1 flex-col gap-3 lg:flex-row">
        {leftOpen && (
          <aside className="order-2 shrink-0 overflow-hidden rounded-lg border border-border bg-surface lg:order-none lg:w-72">
            <LayerPanel
              visibility={visibility}
              counts={counts}
              onToggle={toggleLayer}
              adminLevel={adminLevel}
              onAdminLevel={setAdminLevel}
              sources={detail.data?.sources ?? []}
              eventYear={
                detail.data?.event_date ? Number(detail.data.event_date.slice(0, 4)) : null
              }
            />
          </aside>
        )}

        <div className="relative h-[60dvh] min-w-0 overflow-hidden rounded-lg border border-border lg:h-auto lg:flex-1">
          <MapBoundary>
            <MapCanvas
              key={theme}
              theme={theme}
              bbox={bbox}
              visibility={visibility}
              data={mapData}
              selected={selected}
              onSelect={select}
              onClearSelection={clearSelection}
            />
          </MapBoundary>

          {/* Collapse/expand toggles (desktop). */}
          <button
            type="button"
            onClick={() => setLeftOpen((v) => !v)}
            aria-label={t("sense.toggleLayers")}
            className="absolute left-3 top-3 z-10 hidden items-center gap-1.5 rounded-md border border-border bg-surface/90 px-2.5 py-1.5 text-2xs font-medium text-foreground shadow-e2 backdrop-blur transition-colors hover:bg-accent lg:flex"
          >
            <Layers3 className="h-3.5 w-3.5" />
            {leftOpen ? t("sense.hidePanel") : t("sense.showLayers")}
          </button>
          {!rightOpen && (
            <button
              type="button"
              onClick={() => setRightOpen(true)}
              aria-label={t("sense.toggleDetails")}
              className="absolute right-3 top-3 z-10 hidden items-center gap-1.5 rounded-md border border-border bg-surface/90 px-2.5 py-1.5 text-2xs font-medium text-foreground shadow-e2 backdrop-blur transition-colors hover:bg-accent lg:flex"
            >
              <PanelRightOpen className="h-3.5 w-3.5" />
              {t("sense.showDetails")}
            </button>
          )}
        </div>

        {rightOpen && (
          <aside
            className={cn(
              "order-1 shrink-0 overflow-hidden rounded-lg border border-border bg-surface lg:order-none lg:w-80",
            )}
          >
            <ContextPanel
              selected={selected}
              slug={slug}
              onClose={() => {
                clearSelection();
                setRightOpen(false);
              }}
            />
          </aside>
        )}
      </div>
    </div>
  );
}
