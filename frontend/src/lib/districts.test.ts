import { describe, expect, it } from "vitest";

import { districtLabel } from "@/lib/districts";

const KANDY = {
  pcode: "LK21",
  name_en: "Kandy",
  name_si: "මහනුවර දිස්ත්‍රික",
  name_ta: "கண்டி மாவட்டம்",
};

describe("districtLabel", () => {
  it("uses the official name in each language without the word for district", () => {
    expect(districtLabel(KANDY, "en")).toBe("Kandy");
    expect(districtLabel(KANDY, "si")).toBe("මහනුවර");
    expect(districtLabel(KANDY, "ta")).toBe("கண்டி");
  });

  it("falls back to English when a name is missing", () => {
    expect(districtLabel({ ...KANDY, name_si: null }, "si")).toBe("Kandy");
  });
});
