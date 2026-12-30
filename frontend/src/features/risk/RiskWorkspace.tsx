import { AlertTriangle, ArrowRight, CloudOff, Info } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { MapBoundary } from "@/components/ui/map-boundary";
import { Skeleton } from "@/components/ui/skeleton";
import { Analogs } from "@/features/risk/Analogs";
import { DayStrip } from "@/features/risk/DayStrip";
import { DistrictDetail } from "@/features/risk/DistrictDetail";
import { ModelEvidence } from "@/features/risk/ModelEvidence";
import { Ranking } from "@/features/risk/Ranking";
import { RiskMap } from "@/features/risk/RiskMap";
import { TierDot } from "@/features/risk/TierBadge";
import { type RiskView, useOutlook, useReplayBounds } from "@/features/risk/hooks";
import {
  type HazardFilter,
  TIERS,
  formatDay,
  peakDayIndex,
  rankDistricts,
} from "@/features/risk/logic";
import { useScenarios } from "@/hooks/useScenarios";
import { ApiError, type ReplayEvent } from "@/lib/api";
import { cn } from "@/lib/utils";
import { useUiStore } from "@/store/ui";

const FILTERS: readonly HazardFilter[] = ["worst", "flood", "landslide"];
const REPLAY_DAYS = 7;

/** Scenarios that cover a replayable event, so a replay can hand over to planning. */
const SCENARIO_FOR_EVENT: Record<string, string> = {
  ditwah: "2025-nov-cyclone-ditwah",
  "monsoon-2024": "2024-jun-sw-monsoon-floods",
  "monsoon-2017": "2017-sw-monsoon-kalu-ganga",
};

function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

export function RiskWorkspace() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const theme = useUiStore((s) => s.theme);
  const setScenario = useUiStore((s) => s.setSelectedScenario);
  const scenarios = useScenarios();
  const bounds = useReplayBounds();

  // The view lives in the URL so a replay can be linked to: ?replay=ditwah or ?from=2017-05-23.
  const [params, setParams] = useSearchParams();
  const eventKey = params.get("replay");
  const from = params.get("from");
  const event = bounds.data?.events.find((e) => e.key === eventKey);
  const view = useMemo<RiskView>(() => {
    if (event) return { mode: "replay", start: event.start, end: event.end };
    if (from && /^\d{4}-\d{2}-\d{2}$/.test(from)) {
      const last = bounds.data?.last;
      const end = addDays(from, REPLAY_DAYS - 1);
      return { mode: "replay", start: from, end: last && end > last ? last : end };
    }
    return { mode: "live" };
  }, [event, from, bounds.data?.last]);
  const waitingForEvent = !!eventKey && bounds.isLoading;

  const query = useOutlook(view);
  // The API answers 503 when it is up but the weather provider is not.
  const weatherDown = query.error instanceof ApiError && query.error.status === 503;
  const outlook = query.data;

  const [filter, setFilter] = useState<HazardFilter>("worst");
  const [dayIndex, setDayIndex] = useState(0);
  const [picked, setPicked] = useState<string | null>(null);

  // Open every outlook on its most serious day, with that day's leading district.
  useEffect(() => {
    if (!outlook) return;
    setDayIndex(peakDayIndex(outlook.districts, "worst"));
    setPicked(null);
  }, [outlook]);

  const ranked = useMemo(
    () => (outlook ? rankDistricts(outlook.districts, dayIndex, filter) : []),
    [outlook, dayIndex, filter],
  );
  const selected = picked ?? ranked[0]?.outlook.pcode ?? null;
  const district = outlook?.districts.find((d) => d.pcode === selected);
  const loss = outlook?.recorded.find((r) => r.pcode === selected);

  const planSlug = event ? SCENARIO_FOR_EVENT[event.key] : undefined;
  const canPlan = !!planSlug && !!scenarios.data?.some((s) => s.slug === planSlug);

  return (
    <div className="mx-auto flex w-full max-w-[1500px] flex-col gap-4 p-4 sm:p-6">
      <header className="flex flex-col gap-3">
        <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
          <div className="max-w-2xl">
            <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
              {view.mode === "live" ? t("risk.titleLive") : t("risk.titleReplay")}
            </h1>
            <p className="mt-1 text-sm text-muted-foreground">
              {view.mode === "live" ? t("risk.introLive") : t("risk.introReplay")}
            </p>
          </div>
          {canPlan && planSlug && (
            <Button
              onClick={() => {
                setScenario(planSlug);
                navigate("/decide");
              }}
            >
              {t("risk.planEvent")}
              <ArrowRight className="h-4 w-4" />
            </Button>
          )}
        </div>
        <ViewPicker
          events={bounds.data?.events ?? []}
          first={bounds.data?.first}
          last={bounds.data ? addDays(bounds.data.last, 1 - REPLAY_DAYS) : undefined}
          active={view.mode === "live" ? "live" : (event?.key ?? "custom")}
          start={view.mode === "replay" ? view.start : ""}
          onLive={() => setParams({})}
          onEvent={(key) => setParams({ replay: key })}
          onDate={(day) => setParams({ from: day })}
        />
        <p className="flex items-start gap-2 text-xs text-muted-foreground">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          {t("risk.disclaimer")}
        </p>
        {outlook?.stale && (
          <p className="flex items-start gap-2 rounded-md border border-signal-warn/40 bg-signal-warn/10 px-3 py-2 text-xs text-foreground">
            <CloudOff className="mt-0.5 h-3.5 w-3.5 shrink-0 text-signal-warn" />
            {t("risk.stale", {
              date: formatDay(outlook.issued_at, i18n.language, {
                day: "numeric",
                month: "short",
                year: "numeric",
              }),
            })}
          </p>
        )}
      </header>

      {query.isError ? (
        <div className="flex flex-col items-center gap-3 rounded-lg border border-border bg-surface px-6 py-16 text-center">
          <AlertTriangle className="h-7 w-7 text-signal-warn" />
          <p className="max-w-md text-sm text-foreground">
            {view.mode === "replay"
              ? t("risk.errorReplay")
              : weatherDown
                ? t("risk.errorLive")
                : t("risk.errorServer")}
          </p>
          <div className="flex gap-2">
            <Button variant="secondary" onClick={() => query.refetch()}>
              {t("common.retry")}
            </Button>
            {view.mode === "live" && (
              <Button onClick={() => setParams({ replay: "ditwah" })}>
                {t("risk.openReplay")}
              </Button>
            )}
          </div>
        </div>
      ) : !outlook || waitingForEvent ? (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_26rem]">
          <Skeleton className="h-[34rem]" />
          <Skeleton className="h-[34rem]" />
        </div>
      ) : (
        <>
          <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_26rem]">
            <div className="flex min-w-0 flex-col gap-2">
              <div className="relative h-[26rem] overflow-hidden rounded-lg border border-border sm:h-[34rem]">
                <MapBoundary>
                  <RiskMap
                    key={theme}
                    theme={theme}
                    ranked={ranked}
                    selected={selected}
                    onSelect={setPicked}
                  />
                </MapBoundary>
                <div className="absolute left-2 top-2 z-10 flex rounded-md border border-border bg-surface/95 p-0.5">
                  {FILTERS.map((f) => (
                    <button
                      key={f}
                      type="button"
                      aria-pressed={f === filter}
                      onClick={() => setFilter(f)}
                      className={cn(
                        "rounded px-2.5 py-1 text-xs font-medium transition-colors",
                        f === filter
                          ? "bg-accent text-foreground"
                          : "text-muted-foreground hover:text-foreground",
                      )}
                    >
                      {f === "worst" ? t("risk.bothHazards") : t(`risk.hazard.${f}`)}
                    </button>
                  ))}
                </div>
                <ul className="absolute bottom-2 left-2 z-10 flex flex-col gap-1 rounded-md border border-border bg-surface/95 px-2.5 py-2">
                  {[...TIERS].reverse().map((tier) => (
                    <li key={tier} className="flex items-center gap-2 text-2xs text-foreground">
                      <TierDot tier={tier} />
                      {t(`risk.tier.${tier}`)}
                    </li>
                  ))}
                </ul>
              </div>
              <DayStrip outlook={outlook} filter={filter} index={dayIndex} onChange={setDayIndex} />
            </div>
            <div className="flex max-h-[38.5rem] min-h-0 flex-col overflow-hidden rounded-lg border border-border bg-surface">
              <div className="flex-1 overflow-y-auto">
                <Ranking
                  ranked={ranked}
                  recorded={outlook.recorded}
                  selected={selected}
                  onSelect={setPicked}
                />
              </div>
              <p className="border-t border-border px-3 py-2 text-2xs text-muted-foreground">
                {t("risk.source", { source: outlook.source })}
                {outlook.recorded_source
                  ? ` ${t("risk.recordedSource", { source: outlook.recorded_source })}`
                  : ""}
                {outlook.out_of_fold ? ` ${t("risk.outOfFold")}` : ""}
              </p>
            </div>
          </div>

          {district && (
            <section className="rounded-lg border border-border bg-surface p-4">
              <DistrictDetail district={district} dayIndex={dayIndex} loss={loss} />
            </section>
          )}

          <Analogs view={view} day={outlook.dates[dayIndex]} />
          <ModelEvidence />
        </>
      )}
    </div>
  );
}

interface ViewPickerProps {
  events: ReplayEvent[];
  first: string | undefined;
  last: string | undefined;
  active: string;
  start: string;
  onLive: () => void;
  onEvent: (key: string) => void;
  onDate: (day: string) => void;
}

function ViewPicker(props: ViewPickerProps) {
  const { t, i18n } = useTranslation();
  const chip = (active: boolean) =>
    cn(
      "rounded-md border px-3 py-1.5 text-xs font-medium transition-colors",
      active
        ? "border-primary bg-primary text-primary-foreground"
        : "border-border bg-surface-raised text-foreground hover:bg-accent",
    );
  return (
    <div className="flex flex-wrap items-center gap-2">
      <button
        type="button"
        aria-pressed={props.active === "live"}
        onClick={props.onLive}
        className={chip(props.active === "live")}
      >
        {t("risk.next7")}
      </button>
      <span className="ml-2 text-xs text-muted-foreground">{t("risk.replayLabel")}</span>
      {props.events.map((e) => (
        <button
          key={e.key}
          type="button"
          aria-pressed={props.active === e.key}
          onClick={() => props.onEvent(e.key)}
          className={chip(props.active === e.key)}
        >
          {i18n.exists(`risk.event.${e.key}`) ? t(`risk.event.${e.key}`) : e.name}
        </button>
      ))}
      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        {t("risk.weekFrom")}
        <input
          type="date"
          min={props.first}
          max={props.last}
          value={props.start}
          onChange={(e) => {
            const day = e.target.value;
            if (day && props.first && props.last && day >= props.first && day <= props.last) {
              props.onDate(day);
            }
          }}
          className="rounded-md border border-input bg-surface-raised px-2 py-1 text-xs text-foreground"
        />
      </label>
    </div>
  );
}
