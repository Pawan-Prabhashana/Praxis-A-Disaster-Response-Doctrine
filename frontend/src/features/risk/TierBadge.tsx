import { useTranslation } from "react-i18next";

import type { Tier } from "@/lib/api";
import { cn } from "@/lib/utils";

const DOT: Record<Tier, string> = {
  low: "bg-tier-low",
  elevated: "bg-tier-elevated",
  high: "bg-tier-high",
  extreme: "bg-tier-extreme",
};

export function TierDot({ tier, className }: { tier: Tier; className?: string }) {
  return (
    <span
      className={cn("inline-block h-2.5 w-2.5 shrink-0 rounded-full", DOT[tier], className)}
      aria-hidden
    />
  );
}

export function TierBadge({ tier }: { tier: Tier }) {
  const { t } = useTranslation();
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-xs font-medium text-foreground">
      <TierDot tier={tier} />
      {t(`risk.tier.${tier}`)}
    </span>
  );
}
