import "@/lib/i18n";

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { EMPTY_LEVERS, useDecideStore } from "@/features/decide/store";
import type { OptimizeResult, StrategyOption } from "@/lib/api";

const option = (p: Partial<StrategyOption>): StrategyOption => ({
  role: "alternative",
  levers: { ...EMPTY_LEVERS, activated_shelter_ids: [1, 2, 3] },
  districts: ["Kandy"],
  point_score: 60,
  worst_plausible: 42.2,
  median: 51.9,
  probability_meets_target: 0.12,
  effort: 0.56,
  ...p,
});

const h = vi.hoisted(() => ({ mutate: vi.fn(), data: undefined as unknown }));
vi.mock("@/features/decide/hooks", () => ({
  useOptimize: () => ({ mutate: h.mutate, data: h.data, isPending: false, isError: false }),
}));
vi.mock("@/lib/districts", () => ({ useDistrictNameByEnglish: () => (name: string) => name }));
vi.mock("@/features/decide/builder/PlaybookBuilder", async () => {
  const React = await import("react");
  return {
    NumberField: ({
      label,
      value,
      onChange,
    }: { label: string; value: number; onChange: (v: number) => void }) =>
      React.createElement("label", null, [
        label,
        React.createElement("input", {
          key: "i",
          type: "number",
          value,
          onChange: (e: { target: { value: string } }) => onChange(Number(e.target.value)),
        }),
      ]),
  };
});

import { OptimizePanel } from "@/features/decide/optimize/OptimizePanel";

beforeEach(() => {
  h.mutate.mockReset();
  h.data = undefined;
});

describe("OptimizePanel", () => {
  it("searches within the entered budget", async () => {
    const user = userEvent.setup();
    render(<OptimizePanel slug="s" />);
    const teams = screen.getByLabelText(/response teams/i);
    await user.clear(teams);
    await user.type(teams, "50");
    await user.click(screen.getByRole("button", { name: "Search" }));
    expect(h.mutate).toHaveBeenCalledWith(
      expect.objectContaining({ budget: expect.objectContaining({ response_teams: 50 }) }),
    );
  });

  it("opens a found plan in the builder with its own shelters", async () => {
    h.data = {
      options: [option({ role: "best_value" })],
      baseline: option({ worst_plausible: 32.7, effort: 0.77 }),
      plans_evaluated: 14520,
      samples_per_plan: 200,
      verification_samples: 2000,
      seed: 2026,
    } satisfies OptimizeResult;
    const user = userEvent.setup();
    render(<OptimizePanel slug="s" />);
    const row = screen.getByRole("row", { name: /best value/i });
    expect(within(row).getByText("42.2")).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /suggested default/i })).toBeInTheDocument();
    await user.click(within(row).getByRole("button", { name: /open in builder/i }));
    const s = useDecideStore.getState();
    expect(s.mode).toBe("builder");
    expect(s.autoShelters).toBe(false);
    expect(s.draft.levers.activated_shelter_ids).toEqual([1, 2, 3]);
  });
});
