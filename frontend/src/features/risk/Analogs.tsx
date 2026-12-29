import { useTranslation } from "react-i18next";

import { Skeleton } from "@/components/ui/skeleton";
import { type RiskView, useAnalogs } from "@/features/risk/hooks";
import { formatDay } from "@/features/risk/logic";
import { useDistrictNameByEnglish } from "@/lib/districts";

/** The past storms whose rainfall pattern was closest, with the losses recorded then. */
export function Analogs({ view, day }: { view: RiskView; day: string | undefined }) {
  const { t, i18n } = useTranslation();
  const district = useDistrictNameByEnglish();
  const { data, isLoading, isError } = useAnalogs(view, day);

  return (
    <section className="rounded-lg border border-border bg-surface p-4">
      <h2 className="text-sm font-semibold text-foreground">{t("risk.analogs.title")}</h2>
      <p className="mt-1 text-xs text-muted-foreground">
        {data
          ? t("risk.analogs.intro", { date: formatDay(data.reference_date, i18n.language) })
          : t("risk.analogs.introShort")}
      </p>
      {isLoading && <Skeleton className="mt-3 h-40 w-full" />}
      {isError && <p className="mt-3 text-xs text-muted-foreground">{t("risk.analogs.error")}</p>}
      {data && (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="text-2xs text-muted-foreground">
              <tr className="border-b border-border">
                <th className="py-1.5 pr-3 font-medium">{t("risk.analogs.date")}</th>
                <th className="py-1.5 pr-3 text-right font-medium">{t("risk.analogs.match")}</th>
                <th className="py-1.5 pr-3 text-right font-medium">{t("risk.analogs.rain")}</th>
                <th className="py-1.5 pr-3 text-right font-medium">{t("risk.analogs.deaths")}</th>
                <th className="py-1.5 pr-3 text-right font-medium">{t("risk.analogs.affected")}</th>
                <th className="py-1.5 font-medium">{t("risk.analogs.worst")}</th>
              </tr>
            </thead>
            <tbody>
              {data.analogs.map((a) => (
                <tr key={a.date} className="border-b border-border/60 last:border-0">
                  <td className="whitespace-nowrap py-1.5 pr-3 font-medium text-foreground">
                    {formatDay(a.date, i18n.language, {
                      day: "numeric",
                      month: "short",
                      year: "numeric",
                    })}
                  </td>
                  <td className="py-1.5 pr-3 text-right font-mono">
                    {Math.round(a.similarity * 100)}%
                  </td>
                  <td className="py-1.5 pr-3 text-right font-mono">
                    {Math.round(a.island_rain_mm)}
                  </td>
                  <td className="py-1.5 pr-3 text-right font-mono">{a.deaths.toLocaleString()}</td>
                  <td className="py-1.5 pr-3 text-right font-mono">
                    {a.affected.toLocaleString()}
                  </td>
                  <td className="py-1.5 text-muted-foreground">
                    {a.worst_districts.map((d) => district(d)).join(", ") || t("risk.analogs.none")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-3 text-2xs text-muted-foreground">{t("risk.analogs.note")}</p>
    </section>
  );
}
