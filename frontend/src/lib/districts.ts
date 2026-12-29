import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { useTranslation } from "react-i18next";

import { api } from "@/lib/api";
import type { RiskDistrictProps } from "@/lib/api";

export function useDistrictShapes() {
  return useQuery({
    queryKey: ["risk-districts"],
    queryFn: api.riskDistricts,
    staleTime: Number.POSITIVE_INFINITY,
  });
}

/** The official name in one language, without the word for "district". */
export function districtLabel(props: RiskDistrictProps, language: string): string {
  if (language === "si" && props.name_si) return props.name_si.replace(/\s+දිස්.*$/u, "");
  if (language === "ta" && props.name_ta) return props.name_ta.replace(/\s+மாவ.*$/u, "");
  return props.name_en;
}

/** Looks up a district's name in the interface language, falling back to the given one. */
export function useDistrictName(): (pcode: string, fallback: string) => string {
  const { i18n } = useTranslation();
  const shapes = useDistrictShapes();
  return useMemo(() => {
    const names = new Map(
      (shapes.data?.features ?? []).map((f) => [
        f.properties.pcode,
        districtLabel(f.properties, i18n.language),
      ]),
    );
    return (pcode, fallback) => names.get(pcode) ?? fallback;
  }, [shapes.data, i18n.language]);
}

/** The same lookup for API fields that carry only the English name. */
export function useDistrictNameByEnglish(): (name: string) => string {
  const { i18n } = useTranslation();
  const shapes = useDistrictShapes();
  return useMemo(() => {
    const names = new Map(
      (shapes.data?.features ?? []).map((f) => [
        f.properties.name_en,
        districtLabel(f.properties, i18n.language),
      ]),
    );
    return (name) => names.get(name) ?? name;
  }, [shapes.data, i18n.language]);
}
