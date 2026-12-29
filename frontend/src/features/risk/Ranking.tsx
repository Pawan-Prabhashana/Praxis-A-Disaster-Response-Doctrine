import { useTranslation } from "react-i18next";

import { TierDot } from "@/features/risk/TierBadge";
import { type RankedDistrict, formatChance } from "@/features/risk/logic";
import type { RecordedLoss } from "@/lib/api";
import { useDistrictName } from "@/lib/districts";
import { cn } from "@/lib/utils";

interface RankingProps {
  ranked: RankedDistrict[];
  recorded: RecordedLoss[];
  selected: string | null;
  onSelect: (pcode: string) => void;
}

/** All districts for the chosen day, highest risk first. Replays add the recorded toll. */
export function Ranking({ ranked, recorded, selected, onSelect }: RankingProps) {
  const { t } = useTranslation();
  const name = useDistrictName();
  const losses = new Map(recorded.map((r) => [r.pcode, r]));
  const hasLosses = recorded.length > 0;

  return (
    <table className="w-full text-left text-xs">
      <thead className="sticky top-0 z-[1] bg-surface text-2xs text-muted-foreground">
        <tr className="border-b border-border">
          <th className="px-3 py-2 font-medium">{t("risk.col.district")}</th>
          <th className="px-2 py-2 font-medium">{t("risk.col.tier")}</th>
          <th className="hidden px-2 py-2 font-medium sm:table-cell">{t("risk.col.hazard")}</th>
          <th className="px-2 py-2 text-right font-medium">{t("risk.col.chance")}</th>
          {hasLosses && (
            <th className="px-3 py-2 text-right font-medium">{t("risk.col.recorded")}</th>
          )}
        </tr>
      </thead>
      <tbody>
        {ranked.map(({ outlook, risk }) => {
          const loss = losses.get(outlook.pcode);
          return (
            <tr
              key={outlook.pcode}
              className={cn(
                "border-b border-border/60 transition-colors last:border-0",
                selected === outlook.pcode ? "bg-accent" : "hover:bg-accent/50",
              )}
            >
              <td className="p-0">
                <button
                  type="button"
                  onClick={() => onSelect(outlook.pcode)}
                  aria-pressed={selected === outlook.pcode}
                  className="w-full px-3 py-1.5 text-left font-medium text-foreground"
                >
                  {name(outlook.pcode, outlook.name)}
                </button>
              </td>
              <td className="px-2 py-1.5">
                <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-foreground">
                  <TierDot tier={risk.tier} />
                  {t(`risk.tier.${risk.tier}`)}
                </span>
              </td>
              <td className="hidden px-2 py-1.5 text-muted-foreground sm:table-cell">
                {t(`risk.hazard.${risk.hazard}`)}
              </td>
              <td className="px-2 py-1.5 text-right font-mono text-foreground">
                {formatChance(risk.probability)}
              </td>
              {hasLosses && (
                <td className="px-3 py-1.5 text-right font-mono text-muted-foreground">
                  {loss ? (loss.deaths + loss.missing).toLocaleString() : "0"}
                </td>
              )}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
