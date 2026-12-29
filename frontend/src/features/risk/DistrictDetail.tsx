import { useTranslation } from "react-i18next";
import {
  Area,
  Bar,
  CartesianGrid,
  Cell,
  ComposedChart,
  ErrorBar,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { TierBadge } from "@/features/risk/TierBadge";
import { formatChance, formatDay } from "@/features/risk/logic";
import type { DistrictOutlook, RecordedLoss } from "@/lib/api";
import { useDistrictName } from "@/lib/districts";

const FLOOD = "hsl(var(--hazard-flood))";
const LANDSLIDE = "hsl(var(--hazard-landslide))";
const TICK = { fontSize: 11, fill: "hsl(var(--muted-foreground))" };
const TOOLTIP = {
  background: "hsl(var(--popover))",
  border: "1px solid hsl(var(--border))",
  borderRadius: 8,
  fontSize: 12,
  color: "hsl(var(--popover-foreground))",
};

interface DistrictDetailProps {
  district: DistrictOutlook;
  dayIndex: number;
  loss: RecordedLoss | undefined;
}

export function DistrictDetail({ district, dayIndex, loss }: DistrictDetailProps) {
  const { t, i18n } = useTranslation();
  const name = useDistrictName();
  const label = (iso: string) => formatDay(iso, i18n.language, { day: "numeric", month: "short" });

  const data = district.days.map((d) => ({
    date: label(d.date),
    flood: d.flood.probability * 100,
    landslide: d.landslide.probability * 100,
    floodBand: d.flood.low == null ? null : [d.flood.low * 100, (d.flood.high ?? 0) * 100],
    landslideBand:
      d.landslide.low == null ? null : [d.landslide.low * 100, (d.landslide.high ?? 0) * 100],
    rain: d.rain_mm,
    rainError:
      d.rain_low == null ? null : [d.rain_mm - d.rain_low, (d.rain_high ?? d.rain_mm) - d.rain_mm],
  }));
  const top = Math.max(
    ...district.days.flatMap((d) =>
      [d.flood, d.landslide].map((r) => (r.high ?? r.probability) * 100),
    ),
  );
  const step = [1, 2, 5, 10, 15, 20, 25].find((s) => s * 4 >= top) ?? 25;
  const hasBand = data.some((d) => d.floodBand);
  const current = data[dayIndex]?.date;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <h2 className="text-lg font-semibold text-foreground">
          {name(district.pcode, district.name)}
        </h2>
        <TierBadge tier={district.tier} />
        <span className="text-xs text-muted-foreground">
          {t("risk.peak", {
            chance: formatChance(district.peak_probability),
            hazard: t(`risk.hazard.${district.leading_hazard}`),
            date: formatDay(district.peak_date, i18n.language),
          })}
        </span>
        {loss && (
          <span className="text-xs text-foreground">
            {t("risk.recordedLoss", {
              deaths: loss.deaths.toLocaleString(),
              missing: loss.missing.toLocaleString(),
              affected: loss.affected.toLocaleString(),
            })}
          </span>
        )}
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <figure className="min-w-0">
          <figcaption className="mb-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs font-medium text-foreground">
            {t("risk.chanceTitle")}
            <span className="flex items-center gap-3 font-normal text-muted-foreground">
              <span className="flex items-center gap-1.5">
                <span className="h-0.5 w-3.5 bg-hazard-flood" />
                {t("risk.hazard.flood")}
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-0.5 w-3.5 bg-hazard-landslide" />
                {t("risk.hazard.landslide")}
              </span>
            </span>
          </figcaption>
          <div className="h-48">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -12 }}>
                <CartesianGrid stroke="hsl(var(--border))" vertical={false} />
                <XAxis dataKey="date" tick={TICK} tickLine={false} axisLine={false} />
                <YAxis
                  tick={TICK}
                  tickLine={false}
                  axisLine={false}
                  width={48}
                  domain={[0, step * 4]}
                  ticks={[0, 1, 2, 3, 4].map((i) => i * step)}
                  tickFormatter={(v: number) => `${v}%`}
                />
                {current && (
                  <ReferenceLine
                    x={current}
                    stroke="hsl(var(--muted-foreground))"
                    strokeWidth={1}
                  />
                )}
                <Area dataKey="floodBand" stroke="none" fill={FLOOD} fillOpacity={0.16} />
                <Area dataKey="landslideBand" stroke="none" fill={LANDSLIDE} fillOpacity={0.16} />
                <Line dataKey="flood" stroke={FLOOD} strokeWidth={2} dot={false} />
                <Line dataKey="landslide" stroke={LANDSLIDE} strokeWidth={2} dot={false} />
                <Tooltip
                  contentStyle={TOOLTIP}
                  formatter={(value, key) => {
                    const hazard = String(key).startsWith("flood") ? "flood" : "landslide";
                    const suffix = String(key).endsWith("Band") ? ` ${t("risk.range")}` : "";
                    const text = Array.isArray(value)
                      ? value.map((v) => `${Number(v).toFixed(1)}%`).join(" – ")
                      : `${Number(value).toFixed(1)}%`;
                    return [text, `${t(`risk.hazard.${hazard}`)}${suffix}`];
                  }}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
          <p className="text-2xs text-muted-foreground">
            {hasBand ? t("risk.chanceNoteLive") : t("risk.chanceNoteReplay")}
          </p>
        </figure>

        <figure className="min-w-0">
          <figcaption className="mb-1 text-xs font-medium text-foreground">
            {t("risk.rainTitle")}
          </figcaption>
          <div className="h-48">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -12 }}>
                <CartesianGrid stroke="hsl(var(--border))" vertical={false} />
                <XAxis dataKey="date" tick={TICK} tickLine={false} axisLine={false} />
                <YAxis tick={TICK} tickLine={false} axisLine={false} width={48} />
                <Tooltip
                  contentStyle={TOOLTIP}
                  cursor={{ fill: "hsl(var(--accent))" }}
                  formatter={(value) => [`${Math.round(Number(value))} mm`, t("risk.rain")]}
                />
                <Bar dataKey="rain" maxBarSize={24} radius={[4, 4, 0, 0]}>
                  {data.map((d, i) => (
                    <Cell
                      key={d.date}
                      fill="hsl(var(--muted-foreground))"
                      fillOpacity={i === dayIndex ? 0.95 : 0.5}
                    />
                  ))}
                  {hasBand && (
                    <ErrorBar
                      dataKey="rainError"
                      width={4}
                      strokeWidth={1.5}
                      stroke="hsl(var(--foreground))"
                    />
                  )}
                </Bar>
              </ComposedChart>
            </ResponsiveContainer>
          </div>
          <p className="text-2xs text-muted-foreground">
            {hasBand ? t("risk.rainNoteLive") : t("risk.rainNoteReplay")}
          </p>
        </figure>

        <Drivers district={district} />
      </div>
    </div>
  );
}

function Drivers({ district }: { district: DistrictOutlook }) {
  const { t, i18n } = useTranslation();
  const drivers = [...district.drivers].sort(
    (a, b) => Math.abs(b.contribution) - Math.abs(a.contribution),
  );
  const max = Math.max(...drivers.map((d) => Math.abs(d.contribution)), 0.1);
  const color = district.leading_hazard === "flood" ? "bg-hazard-flood" : "bg-hazard-landslide";

  return (
    <figure className="min-w-0">
      <figcaption className="mb-1 text-xs font-medium text-foreground">
        {t("risk.driversTitle", {
          hazard: t(`risk.hazard.${district.leading_hazard}`),
          date: formatDay(district.peak_date, i18n.language, { day: "numeric", month: "short" }),
        })}
      </figcaption>
      <ul className="flex h-48 flex-col justify-center gap-2.5">
        {drivers.map((d) => {
          const up = d.contribution >= 0;
          const width = `${(Math.abs(d.contribution) / max) * 50}%`;
          return (
            <li key={d.key} className="grid grid-cols-[8.5rem_1fr_2.5rem] items-center gap-2">
              <span className="text-xs text-foreground">{t(`risk.driver.${d.key}`)}</span>
              <span className="relative h-3">
                <span className="absolute inset-y-[-4px] left-1/2 w-px bg-border" aria-hidden />
                <span
                  className={`absolute inset-y-0 ${up ? `left-1/2 rounded-r ${color}` : "right-1/2 rounded-l bg-muted-foreground/50"}`}
                  style={{ width }}
                />
              </span>
              <span className="text-right font-mono text-2xs text-muted-foreground">
                {up ? "+" : "−"}
                {Math.abs(d.contribution).toFixed(1)}
              </span>
            </li>
          );
        })}
      </ul>
      <p className="text-2xs text-muted-foreground">{t("risk.driversNote")}</p>
    </figure>
  );
}
