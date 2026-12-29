import "@/lib/i18n";

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AFTER_ACTION } from "@/features/learn/fixtures";

// The map (MapLibre) and the scatter (Recharts) don't render in jsdom — stub them.
vi.mock("@/features/learn/LearnMap", () => ({ LearnMap: () => <div data-testid="learn-map" /> }));
vi.mock("@/lib/districts", () => ({
  useDistrictName: () => (_pcode: string, fallback: string) => fallback,
}));
vi.mock("@/features/learn/RankScatter", () => ({
  RankScatter: () => <div data-testid="rank-scatter" />,
}));

import { AfterActionView } from "@/features/learn/AfterActionView";

describe("AfterActionView", () => {
  it("says that the review is not the outcome of carrying out the plan", () => {
    render(<AfterActionView aa={AFTER_ACTION} bbox={null} />);
    expect(screen.getByText(/does not show what would have happened/i)).toBeInTheDocument();
    expect(screen.getByText(/Losses: DesInventar Sri Lanka/)).toBeInTheDocument();
  });

  it("leads with the per-strategy verdict, separate from the scenario-level model check", () => {
    render(<AfterActionView aa={AFTER_ACTION} bbox={null} />);
    // Per-strategy headline (differs per playbook).
    expect(screen.getByText("This strategy vs. recorded impact")).toBeInTheDocument();
    expect(screen.getByText("28% of impact covered")).toBeInTheDocument();
    // The estimate's own check, for floods alone and with landslides.
    expect(screen.getByText(/same for every plan on this event/i)).toBeInTheDocument();
    expect(screen.getByText("Flood map alone")).toBeInTheDocument();
    expect(screen.getByText("-0.70")).toBeInTheDocument();
    expect(screen.getByText("With landslide risk")).toBeInTheDocument();
    expect(screen.getByText("-0.50")).toBeInTheDocument();
  });

  it("renders recorded impact with real numbers and honesty flags", () => {
    render(<AfterActionView aa={AFTER_ACTION} bbox={null} />);
    expect(screen.getByText("Recorded losses, 2017")).toBeInTheDocument();
    expect(screen.getByText("real data")).toBeInTheDocument();
    // Ratnapura's real deaths appear.
    expect(screen.getByText("84")).toBeInTheDocument();
    // The no-data district is stated, never a fabricated value.
    expect(screen.getByText(/no recorded data/i)).toBeInTheDocument();
    // Provenance footer distinguishes real recorded vs synthetic predicted inputs.
    expect(screen.getByText(/Recorded losses are real/i)).toBeInTheDocument();
  });

  it("renders the structured lessons with severities", () => {
    render(<AfterActionView aa={AFTER_ACTION} bbox={null} />);
    expect(screen.getByText("Model blind spot: Ratnapura mis-ranked")).toBeInTheDocument();
    expect(screen.getByText("For next time")).toBeInTheDocument();
    expect(screen.getAllByText("crit").length).toBeGreaterThan(0);
  });
});
