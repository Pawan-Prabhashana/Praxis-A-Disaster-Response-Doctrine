import "@/lib/i18n";

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { DEFAULT_VISIBILITY } from "@/features/sense/layers";
import { LayerPanel } from "@/features/sense/panels/LayerPanel";
import type { SourceInfo } from "@/lib/api";

const SOURCES: SourceInfo[] = [
  { key: "hdx-cod-ab-lka", name: "COD-AB admin boundaries", license: "CC BY", is_synthetic: false },
  { key: "synthetic-landslide", name: "Synthetic landslide", license: null, is_synthetic: true },
];

function renderPanel(overrides: Partial<Parameters<typeof LayerPanel>[0]> = {}) {
  const onToggle = vi.fn();
  const onAdminLevel = vi.fn();
  render(
    <LayerPanel
      visibility={{ ...DEFAULT_VISIBILITY }}
      counts={{ roads: 5398, incidents: 3341, landslide: 3 }}
      onToggle={onToggle}
      adminLevel={2}
      onAdminLevel={onAdminLevel}
      sources={SOURCES}
      {...overrides}
    />,
  );
  return { onToggle, onAdminLevel };
}

describe("LayerPanel", () => {
  it("marks roads as part inferred", () => {
    renderPanel();
    const roads = screen.getByRole("switch", { name: /road network/i });
    expect(within(roads).getByText(/part inferred/i)).toBeInTheDocument();
  });

  it("does not mark observed layers as inferred", () => {
    renderPanel();
    for (const name of [/landslide-prone slopes/i, /historical incidents/i]) {
      const layer = screen.getByRole("switch", { name });
      expect(within(layer).queryByText(/inferred/i)).not.toBeInTheDocument();
    }
  });

  it("leaves out a layer that the scenario does not have", () => {
    renderPanel({ counts: { roads: 10, observedLandslides: 0 } });
    expect(screen.queryByRole("switch", { name: /observed landslides/i })).not.toBeInTheDocument();
  });

  it("calls onToggle with the layer key when a layer is clicked", async () => {
    const user = userEvent.setup();
    const { onToggle } = renderPanel();
    await user.click(screen.getByRole("switch", { name: /road network/i }));
    expect(onToggle).toHaveBeenCalledWith("roads");
  });

  it("shows live feature counts", () => {
    renderPanel();
    expect(screen.getByText("5,398")).toBeInTheDocument();
    expect(screen.getByText("3,341")).toBeInTheDocument();
  });
});
