import { CloudRain, Droplets, Radio, Thermometer, Waves, WifiOff, Wind } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { useCurrentConditions } from "@/features/sense/hooks";
import { useOnlineStatus } from "@/hooks/useOnlineStatus";
import type { CurrentConditions } from "@/lib/api";
import { cn } from "@/lib/utils";

function num(value: number | null | undefined, digits = 0): string {
  return value == null ? "—" : value.toFixed(digits);
}

function timeLabel(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

function Metric({
  icon: Icon,
  label,
  value,
  unit,
}: {
  icon: typeof Thermometer;
  label: string;
  value: string;
  unit: string;
}) {
  return (
    <div className="flex items-center gap-2.5 rounded-md border border-border bg-background/50 px-3 py-2">
      <Icon className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
      <div className="min-w-0">
        <div className="text-2xs uppercase tracking-wider text-muted-foreground">{label}</div>
        <div className="text-sm font-semibold text-foreground">
          {value}
          {value !== "—" && (
            <span className="ml-0.5 text-2xs font-normal text-muted-foreground">{unit}</span>
          )}
        </div>
      </div>
    </div>
  );
}

/**
 * Live regional conditions for the scenario area — the one live surface in
 * Praxis. It is deliberately and repeatedly labelled: this is current weather in
 * the region for context, NOT the historical event being replayed and NOT an
 * official disaster alert. Offline or on a failed refresh it shows the last-known
 * reading behind a clear stale/offline flag — never fabricated, never presented
 * as current.
 */
export function CurrentConditionsPanel({ slug }: { slug: string | null }) {
  const { t } = useTranslation();
  const online = useOnlineStatus();
  const { data, isLoading, isError } = useCurrentConditions(slug);

  if (isLoading && !data) {
    return (
      <section aria-label={t("sense.live.title")} className="space-y-3">
        <Skeleton className="h-5 w-32" />
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-24 w-full" />
      </section>
    );
  }

  if ((isError || !data) && !data) {
    return (
      <section aria-label={t("sense.live.title")} className="space-y-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <Radio className="h-4 w-4 text-muted-foreground" aria-hidden />
          {t("sense.live.title")}
        </div>
        <p className="text-sm text-muted-foreground">{t("sense.live.error")}</p>
      </section>
    );
  }

  const cond = data as CurrentConditions;
  // Stale = browser offline, backend-flagged stale (its own fetch failed), or a
  // failed refetch that left us showing the previous reading.
  const stale = !online || cond.stale || isError;

  return (
    <section aria-label={t("sense.live.title")} className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <Radio className="h-4 w-4 text-signal-info" aria-hidden />
          {t("sense.live.title")}
        </div>
        {stale ? (
          <Badge variant="warn">
            <WifiOff className="h-3 w-3" aria-hidden />
            {!online ? t("sense.live.offline") : t("sense.live.stale")}
          </Badge>
        ) : (
          <Badge variant="ok">
            <span className="relative flex h-2 w-2" aria-hidden>
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-signal-ok opacity-75" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-signal-ok" />
            </span>
            {t("sense.live.badge")}
          </Badge>
        )}
      </div>

      <p className="rounded-md border border-signal-info/30 bg-signal-info/10 px-3 py-2 text-2xs leading-relaxed text-muted-foreground">
        {t("sense.live.disclaimer")}
      </p>

      <div className="text-2xs text-muted-foreground">
        {t("sense.live.location")}:{" "}
        <span className="font-medium text-foreground">{cond.location.name}</span>
      </div>

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <Metric
          icon={Thermometer}
          label={t("sense.live.temperature")}
          value={num(cond.temperature_c, 1)}
          unit="°C"
        />
        <Metric
          icon={Droplets}
          label={t("sense.live.rainNow")}
          value={num(cond.precipitation_mm, 1)}
          unit="mm"
        />
        <Metric
          icon={Wind}
          label={t("sense.live.wind")}
          value={num(cond.wind_speed_ms, 1)}
          unit="m/s"
        />
        {cond.discharge && (
          <Metric
            icon={Waves}
            label={t("sense.live.currentDischarge")}
            value={num(cond.discharge.current_m3s, 0)}
            unit="m³/s"
          />
        )}
      </div>

      {cond.rain_forecast.length > 0 && (
        <div>
          <div className="mb-1.5 flex items-center gap-1.5 text-2xs font-medium uppercase tracking-wider text-muted-foreground">
            <CloudRain className="h-3.5 w-3.5" aria-hidden />
            {t("sense.live.rainOutlook")}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {cond.rain_forecast.map((d) => (
              <div
                key={d.date}
                className="flex flex-col items-center rounded-md border border-border bg-background/50 px-2 py-1"
              >
                <span className="text-2xs text-muted-foreground">{d.date.slice(5)}</span>
                <span className="text-xs font-semibold text-foreground">
                  {num(d.precipitation_mm, 1)}
                  <span className="ml-0.5 text-2xs font-normal text-muted-foreground">mm</span>
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {cond.discharge && cond.discharge.series.length > 0 && (
        <div>
          <div className="mb-1 flex items-center gap-1.5 text-2xs font-medium uppercase tracking-wider text-muted-foreground">
            <Waves className="h-3.5 w-3.5" aria-hidden />
            {t("sense.live.dischargeOutlook")}
          </div>
          <div className="text-2xs text-muted-foreground">
            {cond.discharge.river_name} · {cond.discharge.point_name}
          </div>
        </div>
      )}

      <Separator />

      {stale && (
        <p className={cn("text-2xs", !online ? "text-signal-warn" : "text-muted-foreground")}>
          {!online ? t("sense.live.offlineNote") : t("sense.live.staleNote")}
        </p>
      )}

      <div className="flex flex-col gap-0.5 text-2xs text-muted-foreground">
        <span>
          {t("sense.live.updated")}: {timeLabel(cond.fetched_at)}
        </span>
        <span>
          {t("sense.live.source")}:{" "}
          <a
            href={cond.source_url}
            target="_blank"
            rel="noreferrer"
            className="underline decoration-dotted underline-offset-2 hover:text-foreground"
          >
            {cond.source}
          </a>
        </span>
      </div>
    </section>
  );
}
