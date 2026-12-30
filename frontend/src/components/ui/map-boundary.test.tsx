import { render, screen } from "@testing-library/react";
import { useEffect } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MapBoundary } from "@/components/ui/map-boundary";
import "@/lib/i18n";

function MapWithoutWebGL() {
  useEffect(() => {
    throw new Error("Failed to initialize WebGL");
  }, []);
  return <div>map</div>;
}

afterEach(() => vi.restoreAllMocks());

describe("MapBoundary", () => {
  it("replaces only the map when it cannot start", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    render(
      <>
        <p>District ranking</p>
        <MapBoundary>
          <MapWithoutWebGL />
        </MapBoundary>
      </>,
    );
    expect(screen.getByText("District ranking")).toBeInTheDocument();
    expect(screen.getByText(/needs WebGL/)).toBeInTheDocument();
  });
});
