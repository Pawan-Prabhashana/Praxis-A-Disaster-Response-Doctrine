import { ArrowRight, History } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { LogoMark } from "@/components/shell/Logo";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { LOOP_ITEMS } from "@/config/nav";
import { TierBadge } from "@/features/risk/TierBadge";
import { useModelCard, useOutlook } from "@/features/risk/hooks";
import { formatChance, formatDay } from "@/features/risk/logic";
import { useDistrictName, useDistrictNameByEnglish } from "@/lib/districts";

const STAGE_SUMMARY_KEYS: Record<string, string> = {
  "/sense": "stage.sense.summary",
  "/decide": "stage.decide.summary",
  "/act": "stage.act.summary",
  "/learn": "stage.learn.summary",
};
const LIVE = { mode: "live" } as const;
const SHOWN = 5;

export default function LandingRoute() {
  const { t } = useTranslation();
  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-10 sm:px-8 lg:py-16">
      <section className="grid items-center gap-10 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <div>
          <h1 className="max-w-2xl text-balance text-4xl font-semibold leading-tight tracking-tight text-foreground sm:text-5xl">
            {t("landing.title")}
          </h1>
          <p className="mt-5 max-w-xl text-lg leading-relaxed text-muted-foreground">
            {t("landing.subtitle")}
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Button asChild size="lg">
              <Link to="/risk">
                {t("landing.enter")}
                <ArrowRight className="h-4 w-4" />
              </Link>
            </Button>
            <Button asChild size="lg" variant="secondary">
              <Link to="/risk?replay=ditwah">
                <History className="h-4 w-4" />
                {t("landing.replay")}
              </Link>
            </Button>
          </div>
        </div>
        <LogoMark className="hidden h-72 w-72 lg:block" />
      </section>

      <section className="mt-14 grid gap-4 lg:grid-cols-2">
        <LiveOutlookCard />
        <EvidenceCard />
      </section>

      <section className="mt-14">
        <h2 className="text-lg font-semibold text-foreground">{t("landing.loopTitle")}</h2>
        <ol className="mt-4 grid overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-2 lg:grid-cols-4 [&>li]:bg-card gap-px">
          {LOOP_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <li key={item.path}>
                <Link
                  to={item.path}
                  className="flex h-full flex-col p-5 transition-colors hover:bg-accent focus-visible:ring-inset"
                >
                  <span className="flex items-center gap-2.5 text-base font-semibold text-foreground">
                    <Icon className="h-5 w-5 text-primary" />
                    {t(item.labelKey)}
                  </span>
                  <span className="mt-2 text-sm leading-relaxed text-muted-foreground">
                    {t(STAGE_SUMMARY_KEYS[item.path] ?? "")}
                  </span>
                </Link>
              </li>
            );
          })}
        </ol>
      </section>
    </div>
  );
}

/** The districts at most risk over the coming week. */
function LiveOutlookCard() {
  const { t, i18n } = useTranslation();
  const name = useDistrictName();
  const { data, isLoading } = useOutlook(LIVE);
  const top = (data?.districts ?? []).filter((d) => d.tier !== "low").slice(0, SHOWN);

  return (
    <div className="rounded-lg border border-border bg-card p-5">
      <h2 className="text-base font-semibold text-foreground">{t("landing.outlookTitle")}</h2>
      {isLoading ? (
        <Skeleton className="mt-3 h-36 w-full" />
      ) : !data ? (
        <p className="mt-3 text-sm text-muted-foreground">{t("landing.outlookError")}</p>
      ) : top.length === 0 ? (
        <p className="mt-3 text-sm text-muted-foreground">{t("landing.outlookNone")}</p>
      ) : (
        <ul className="mt-2 divide-y divide-border">
          {top.map((d) => (
            <li key={d.pcode} className="grid grid-cols-[1fr_auto] gap-x-4 py-2.5 sm:grid-cols-3">
              <span className="text-sm font-medium text-foreground">{name(d.pcode, d.name)}</span>
              <TierBadge tier={d.tier} />
              <span className="col-span-2 text-xs text-muted-foreground sm:col-span-1 sm:text-right">
                {t(`risk.hazard.${d.leading_hazard}`)} {formatChance(d.peak_probability)},{" "}
                {formatDay(d.peak_date, i18n.language, { day: "numeric", month: "short" })}
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-3 text-2xs text-muted-foreground">{t("risk.disclaimer")}</p>
    </div>
  );
}

function EvidenceCard() {
  const { t } = useTranslation();
  const { data } = useModelCard();
  const byName = useDistrictNameByEnglish();
  const share = data && `${Math.round(data.evaluation.case_study.toll_share_in_top_4 * 100)}%`;
  return (
    <div className="flex flex-col rounded-lg border border-border bg-card p-5">
      <h2 className="text-base font-semibold text-foreground">{t("landing.evidenceTitle")}</h2>
      {share ? (
        <>
          <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
            {t("landing.evidenceBody", { share })}
          </p>
          <table className="mt-3 w-full text-sm">
            <thead className="text-xs text-muted-foreground">
              <tr className="border-b border-border">
                <th className="py-1.5 text-left font-medium">{t("risk.col.district")}</th>
                <th className="py-1.5 text-right font-medium">{t("risk.col.chance")}</th>
                <th className="py-1.5 text-right font-medium">{t("risk.col.recorded")}</th>
              </tr>
            </thead>
            <tbody>
              {data.evaluation.case_study.top_landslide_districts.map((d) => (
                <tr key={d.name} className="border-b border-border/60 last:border-0">
                  <td className="py-1.5 font-medium text-foreground">{byName(d.name)}</td>
                  <td className="py-1.5 text-right font-mono text-foreground">
                    {formatChance(d.probability)}
                  </td>
                  <td className="py-1.5 text-right font-mono text-foreground">
                    {d.deaths_and_missing}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      ) : (
        <Skeleton className="mt-3 h-24 w-full" />
      )}
      <Link
        to="/risk?replay=ditwah"
        className="mt-auto inline-flex items-center gap-1.5 pt-4 text-sm font-medium text-primary hover:underline"
      >
        {t("landing.evidenceLink")}
        <ArrowRight className="h-4 w-4" />
      </Link>
    </div>
  );
}
