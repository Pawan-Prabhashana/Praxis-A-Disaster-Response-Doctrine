import "@/lib/i18n";

import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { CurrentConditionsPanel } from "@/features/sense/panels/CurrentConditionsPanel";
import type { CurrentConditions } from "@/lib/api";

const useCurrentConditions = vi.fn();
const useOnlineStatus = vi.fn(() => true);

vi.mock("@/features/sense/hooks", () => ({
  useCurrentConditions: (slug: string | null) => useCurrentConditions(slug),
}));
vi.mock("@/hooks/useOnlineStatus", () => ({
  useOnlineStatus: () => useOnlineStatus(),
}));

const LIVE: CurrentConditions = {
  scenario_slug: "2017-sw-monsoon-kalu-ganga",
  is_live: true,
  stale: false,
  fetched_at: "2026-09-20T10:00:00Z",
  source: "Open-Meteo",
  source_url: "https://open-meteo.com/",
  disclaimer: "backend disclaimer",
  stale_reason: null,
  location: { name: "Ratnapura", lat: 6.7, lon: 80.4 },
  observed_at: "2026-09-20T10:00",
  temperature_c: 28.5,
  precipitation_mm: 0.4,
  wind_speed_ms: 2.7,
  rain_forecast: [
    { date: "2026-09-20", precipitation_mm: 3.0 },
    { date: "2026-09-21", precipitation_mm: 22.0 },
  ],
  discharge: {
    river_name: "Kalu Ganga",
    point_name: "Ratnapura",
    lat: 6.7,
    lon: 80.4,
    current_m3s: 140,
    series: [{ date: "2026-09-20", discharge_m3s: 140 }],
  },
};

function query(over: Partial<{ data: unknown; isLoading: boolean; isError: boolean }>) {
  return { data: LIVE, isLoading: false, isError: false, ...over };
}

describe("CurrentConditionsPanel", () => {
  beforeEach(() => {
    useOnlineStatus.mockReturnValue(true);
  });

  it("labels a fresh reading LIVE and never as the historical event", () => {
    useCurrentConditions.mockReturnValue(query({}));
    render(<CurrentConditionsPanel slug="2017-sw-monsoon-kalu-ganga" />);

    expect(screen.getByText(/^live$/i)).toBeInTheDocument();
    expect(screen.getByText(/not the historical event/i)).toBeInTheDocument();
    expect(screen.getByText(/28\.5/)).toBeInTheDocument();
    expect(screen.getByText("Ratnapura")).toBeInTheDocument();
  });

  it("flags a backend-stale reading and keeps the last-known values", () => {
    useCurrentConditions.mockReturnValue(
      query({ data: { ...LIVE, stale: true, stale_reason: "fetch failed" } }),
    );
    render(<CurrentConditionsPanel slug="2017-sw-monsoon-kalu-ganga" />);

    expect(screen.getByText(/^stale$/i)).toBeInTheDocument();
    expect(screen.getByText(/last successful reading/i)).toBeInTheDocument();
    expect(screen.getByText(/28\.5/)).toBeInTheDocument();
  });

  it("shows an OFFLINE flag when the browser is offline", () => {
    useOnlineStatus.mockReturnValue(false);
    useCurrentConditions.mockReturnValue(query({}));
    render(<CurrentConditionsPanel slug="2017-sw-monsoon-kalu-ganga" />);

    expect(screen.getByText(/^offline$/i)).toBeInTheDocument();
    expect(screen.getByText(/you are offline/i)).toBeInTheDocument();
  });

  it("shows an error message when nothing can be served", () => {
    useCurrentConditions.mockReturnValue(query({ data: undefined, isError: true }));
    render(<CurrentConditionsPanel slug="2017-sw-monsoon-kalu-ganga" />);

    expect(screen.getByText(/unavailable right now/i)).toBeInTheDocument();
  });
});
