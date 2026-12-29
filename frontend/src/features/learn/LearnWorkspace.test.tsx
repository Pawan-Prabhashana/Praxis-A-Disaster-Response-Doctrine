import i18n from "@/lib/i18n";

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import en from "@/config/locales/en";
import si from "@/config/locales/si";
import ta from "@/config/locales/ta";
import { AFTER_ACTION } from "@/features/learn/fixtures";
import { useUiStore } from "@/store/ui";

const h = vi.hoisted(() => ({
  mutate: vi.fn(),
  playbook: { id: 2, name: "Wide coverage", score_result: { overall: 82.6 } },
  // Recorded-outcomes availability toggled per test.
  outcomes: { has_recorded_outcomes: true, no_outcomes_reason: null } as {
    has_recorded_outcomes: boolean;
    no_outcomes_reason: string | null;
  },
}));

vi.mock("@/features/decide/hooks", () => ({
  usePlaybooks: () => ({ data: [h.playbook], isLoading: false }),
}));
vi.mock("@/features/sense/hooks", () => ({
  useScenarioDetail: () => ({ data: { bbox: null } }),
}));
vi.mock("@/features/learn/hooks", () => ({
  useAfterActions: () => ({ data: [{ id: 1 }] }),
  useCreateAfterAction: () => ({
    mutate: h.mutate,
    isPending: false,
    isError: false,
    data: undefined,
  }),
}));
vi.mock("@tanstack/react-query", () => ({
  // Route by queryKey: the recorded-outcomes query vs. the after-action query.
  useQuery: ({ queryKey }: { queryKey: unknown[] }) =>
    queryKey[0] === "recorded-outcomes"
      ? { data: h.outcomes }
      : { data: AFTER_ACTION, isLoading: false },
}));
vi.mock("@/features/learn/AfterActionView", () => ({
  AfterActionView: ({ aa }: { aa: typeof AFTER_ACTION }) => (
    <div data-testid="aa-view">{aa.result.playbook_name}</div>
  ),
}));
vi.mock("@/lib/api", () => ({ api: { getAfterAction: vi.fn(), recordedOutcomes: vi.fn() } }));

import { LearnWorkspace } from "@/features/learn/LearnWorkspace";

beforeEach(() => {
  useUiStore.setState({ selectedScenarioSlug: "2017-sw-monsoon-kalu-ganga" });
  h.outcomes = { has_recorded_outcomes: true, no_outcomes_reason: null };
});
afterEach(async () => {
  h.mutate.mockReset();
  await i18n.changeLanguage("en");
});

describe("LearnWorkspace", () => {
  it("renders the after-action when recorded outcomes exist", () => {
    render(<LearnWorkspace />);
    expect(screen.getByTestId("aa-view")).toHaveTextContent("Wide coverage");
  });

  it("runs an after-action for the selected playbook", async () => {
    const user = userEvent.setup();
    render(<LearnWorkspace />);
    await user.click(screen.getByRole("button", { name: /after-action/i }));
    expect(h.mutate).toHaveBeenCalledTimes(1);
    const arg = h.mutate.mock.calls[0]?.[0] as { id: number; body: object } | undefined;
    expect(arg?.id).toBe(2);
  });

  it("shows the no-outcomes state and disables generate when no outcomes exist", () => {
    h.outcomes = { has_recorded_outcomes: false, no_outcomes_reason: "ends 2019" };
    render(<LearnWorkspace />);
    expect(screen.getByTestId("learn-no-outcomes")).toBeInTheDocument();
    expect(screen.queryByTestId("aa-view")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /after-action/i })).toBeDisabled();
  });

  it.each([
    ["en", en],
    ["si", si],
    ["ta", ta],
  ])("renders the localized no-outcomes title in %s", async (lng, messages) => {
    h.outcomes = { has_recorded_outcomes: false, no_outcomes_reason: "ends 2019" };
    await i18n.changeLanguage(lng);
    render(<LearnWorkspace />);
    expect(screen.getByText(messages.learn.noOutcomes.title)).toBeInTheDocument();
  });
});
