import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";

const FOREVER = Number.POSITIVE_INFINITY;
const LIVE_REFRESH = 30 * 60_000;

export type RiskView = { mode: "live" } | { mode: "replay"; start: string; end: string };

/** The live outlook, or the model run over past observed rainfall. */
export function useOutlook(view: RiskView) {
  return useQuery({
    queryKey: view.mode === "live" ? ["risk-live"] : ["risk-replay", view.start, view.end],
    queryFn: () =>
      view.mode === "live" ? api.riskOutlook() : api.riskReplay(view.start, view.end),
    staleTime: view.mode === "live" ? LIVE_REFRESH : FOREVER,
    refetchInterval: view.mode === "live" ? LIVE_REFRESH : false,
    retry: 1,
  });
}

/** Past storms like the wettest coming day (live) or like one past day (replay). */
export function useAnalogs(view: RiskView, day: string | undefined) {
  const replay = view.mode === "replay";
  return useQuery({
    queryKey: replay ? ["risk-analogs", day] : ["risk-analogs", "live"],
    queryFn: () => (replay ? api.riskReplayAnalogs(day as string) : api.riskAnalogs()),
    enabled: replay ? !!day : true,
    staleTime: replay ? FOREVER : LIVE_REFRESH,
    retry: 1,
  });
}

export function useReplayBounds() {
  return useQuery({
    queryKey: ["risk-replay-bounds"],
    queryFn: api.riskReplayBounds,
    staleTime: FOREVER,
  });
}

export function useModelCard() {
  return useQuery({ queryKey: ["risk-model"], queryFn: api.riskModel, staleTime: FOREVER });
}
