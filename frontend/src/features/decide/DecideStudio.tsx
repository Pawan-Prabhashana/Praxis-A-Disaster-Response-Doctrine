import { GitCompareArrows, PencilRuler, Sparkles } from "lucide-react";
import { useEffect, useMemo } from "react";
import { useTranslation } from "react-i18next";

import { Skeleton } from "@/components/ui/skeleton";
import { PlaybookList } from "@/features/decide/PlaybookList";
import { PlaybookBuilder } from "@/features/decide/builder/PlaybookBuilder";
import { CompareView } from "@/features/decide/compare/CompareView";
import { usePlaybookDefaults } from "@/features/decide/hooks";
import { OptimizePanel } from "@/features/decide/optimize/OptimizePanel";
import { useDecideStore } from "@/features/decide/store";
import { useScenarioDetail } from "@/features/sense/hooks";
import { cn } from "@/lib/utils";
import { useUiStore } from "@/store/ui";

export function DecideStudio() {
  const { t } = useTranslation();
  const slug = useUiStore((s) => s.selectedScenarioSlug);

  const detail = useScenarioDetail(slug);
  const defaults = usePlaybookDefaults(slug);
  const mode = useDecideStore((s) => s.mode);
  const setMode = useDecideStore((s) => s.setMode);
  const scenario = useDecideStore((s) => s.scenario);
  const switchScenario = useDecideStore((s) => s.switchScenario);

  // Begin every scenario from its own suggested plan.
  useEffect(() => {
    if (slug && defaults.data && scenario !== slug) switchScenario(slug, defaults.data);
  }, [slug, scenario, defaults.data, switchScenario]);

  const bbox = useMemo<[number, number, number, number] | null>(() => {
    const b = detail.data?.bbox;
    return b ? [b.min_lon, b.min_lat, b.max_lon, b.max_lat] : null;
  }, [detail.data]);

  if (!slug) {
    return (
      <div className="flex h-full items-center justify-center p-8 text-center text-muted-foreground">
        {t("decide.noScenario")}
      </div>
    );
  }

  // Until the new scenario's plan is in place, the draft still belongs to the old one.
  const ready = scenario === slug;
  const tabs = [
    { key: "builder" as const, label: t("decide.builderTab"), icon: PencilRuler },
    { key: "optimize" as const, label: t("decide.optimizeTab"), icon: Sparkles },
    { key: "compare" as const, label: t("decide.compareTab"), icon: GitCompareArrows },
  ];

  return (
    <div className="flex flex-col gap-3 p-3 lg:h-full">
      <div className="flex items-center gap-1 overflow-x-auto rounded-lg border border-border bg-surface p-1">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const active = mode === tab.key;
          return (
            <button
              key={tab.key}
              type="button"
              onClick={() => setMode(tab.key)}
              className={cn(
                "flex shrink-0 items-center gap-2 whitespace-nowrap rounded-md px-3 py-1.5 sm:px-4 text-sm font-medium transition-colors",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                active
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:bg-accent hover:text-foreground",
              )}
            >
              <Icon className="h-4 w-4" />
              {tab.label}
            </button>
          );
        })}
        <span className="ml-auto hidden pr-2 text-2xs text-muted-foreground lg:inline">
          {detail.data?.name ?? ""}
        </span>
      </div>

      <div className="flex min-h-0 flex-1 flex-col gap-3 lg:flex-row">
        <aside className="max-h-60 shrink-0 overflow-hidden rounded-lg border border-border bg-surface lg:max-h-none lg:w-64">
          <PlaybookList slug={slug} />
        </aside>

        <div className="min-w-0 flex-1">
          {mode === "builder" && ready && <PlaybookBuilder slug={slug} bbox={bbox} />}
          {mode === "builder" && !ready && <Skeleton className="h-full min-h-96 w-full" />}
          {mode === "optimize" && <OptimizePanel key={slug} slug={slug} />}
          {mode === "compare" && <CompareView slug={slug} />}
        </div>
      </div>
    </div>
  );
}
