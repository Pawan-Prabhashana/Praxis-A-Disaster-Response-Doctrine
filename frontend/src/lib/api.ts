/**
 * Typed API client for the Praxis backend.
 *
 * A thin wrapper over `fetch` that centralises the base URL, JSON handling,
 * timeouts, and error shaping. Response types mirror the backend Pydantic
 * schemas so the two stay in lock-step.
 */

import { env } from "@/config/env";
import { askForEditKey, storedEditKey } from "@/lib/editKey";

export type ComponentStatus = "ok" | "error";

export interface HealthResponse {
  status: ComponentStatus;
  db: ComponentStatus;
  version: string;
  environment: string;
}

export interface ScenarioSummary {
  id: string;
  name: string;
}

export interface MetaResponse {
  app_name: string;
  version: string;
  environment: string;
  scenarios: ScenarioSummary[];
}

export type HazardType = "flood" | "landslide" | "cyclone" | "multi";
export type ScenarioStatus = "historical" | "simulated" | "live";

/** A scenario as returned by GET /api/v1/scenarios. */
export interface Scenario {
  id: number;
  slug: string;
  name: string;
  hazard_type: HazardType;
  status: ScenarioStatus;
  event_date: string | null;
}

export interface SourceInfo {
  key: string;
  name: string;
  license: string | null;
  is_synthetic: boolean;
}

export interface ScenarioBBox {
  min_lon: number;
  min_lat: number;
  max_lon: number;
  max_lat: number;
}

export interface ScenarioDetail extends Scenario {
  description: string | null;
  bbox: ScenarioBBox | null;
  center: { lon: number; lat: number } | null;
  layers: Record<string, number>;
  summary: ScenarioTotals;
  sources: SourceInfo[];
}

/** Headline figures over the scenario's districts; losses are null when no source covers it. */
export interface ScenarioTotals {
  districts: number;
  population: number;
  flood_exposed: number;
  landslide_exposed: number;
  flooded_km2: number;
  deaths: number | null;
  missing: number | null;
  affected: number | null;
}

// --- GeoJSON (light typings; geometry passed through to MapLibre as-is) ------
export interface GeoGeometry {
  type: string;
  coordinates: unknown;
}

export interface GeoFeature<P> {
  type: "Feature";
  geometry: GeoGeometry;
  properties: P;
}

export interface GeoFeatureCollection<P> {
  type: "FeatureCollection";
  features: GeoFeature<P>[];
}

export interface AdminProps {
  id: number;
  pcode: string;
  level: number;
  name_en: string;
  name_si: string | null;
  name_ta: string | null;
  population: number | null;
  source: string;
  is_synthetic: boolean;
}

export interface HazardProps {
  id: number;
  layer_type: string;
  name: string;
  severity_class: number | null;
  severity_label: string | null;
  is_synthetic: boolean;
  source: string;
}

export interface ShelterProps {
  id: number;
  name: string;
  kind: string;
  capacity: number | null;
  is_synthetic: boolean;
  source: string;
  note: string;
}

export interface IncidentProps {
  id: number;
  type: string;
  severity: string | null;
  occurred_at: string | null;
  description: string | null;
  is_synthetic: boolean;
  source: string;
}

export interface RoadProps {
  id: number;
  name: string | null;
  road_class: string | null;
  closed: boolean;
  closure_reason: string | null;
  closure_is_synthetic: boolean | null;
  source: string;
}

export interface RiverProps {
  id: number;
  key: string;
  name: string;
  river_name: string | null;
  source: string;
}

// --- River discharge (GloFAS ensemble) --------------------------------------
export interface DischargeDay {
  valid_date: string;
  mean: number | null;
  median: number | null;
  p25: number | null;
  p75: number | null;
  min: number | null;
  max: number | null;
}

export interface RiverPointDischarge {
  river_point_id: number;
  key: string;
  name: string;
  river_name: string | null;
  lon: number;
  lat: number;
  source: string;
  is_synthetic: boolean;
  series: DischargeDay[];
}

export interface DischargeResponse {
  scenario_slug: string;
  points: RiverPointDischarge[];
}

// --- Live current conditions (Open-Meteo, regional; NOT the historic event) -
export interface ConditionsLocation {
  name: string;
  lat: number;
  lon: number;
}

export interface RainForecastDay {
  date: string;
  precipitation_mm: number | null;
}

export interface DischargeOutlookDay {
  date: string;
  discharge_m3s: number | null;
}

export interface DischargeOutlook {
  river_name: string;
  point_name: string;
  lat: number;
  lon: number;
  current_m3s: number | null;
  series: DischargeOutlookDay[];
}

/** Live regional conditions. `stale` = last-known served because a live fetch failed. */
export interface CurrentConditions {
  scenario_slug: string;
  is_live: boolean;
  stale: boolean;
  fetched_at: string;
  source: string;
  source_url: string;
  disclaimer: string;
  stale_reason: string | null;
  location: ConditionsLocation;
  observed_at: string | null;
  temperature_c: number | null;
  precipitation_mm: number | null;
  wind_speed_ms: number | null;
  rain_forecast: RainForecastDay[];
  discharge: DischargeOutlook | null;
}

/** Error raised for non-2xx responses or transport/timeout failures. */
export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

const DEFAULT_TIMEOUT_MS = 30_000;

/** Fetch with a timeout. A server that protects saving answers 401; ask for its key once. */
async function send(path: string, init: RequestInit = {}, retry = true): Promise<Response> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), DEFAULT_TIMEOUT_MS);
  const key = storedEditKey();
  let response: Response;
  try {
    response = await fetch(`${env.apiBaseUrl}${path}`, {
      ...init,
      signal: controller.signal,
      headers: {
        Accept: "application/json",
        ...(key && init.method ? { "X-Praxis-Key": key } : {}),
        ...init.headers,
      },
    });
  } catch (error) {
    // status 0: the request never reached the server (offline or timed out).
    throw new ApiError(error instanceof Error ? error.message : "Network request failed", 0);
  } finally {
    clearTimeout(timeout);
  }
  if (response.status === 401 && retry && askForEditKey()) return send(path, init, false);
  if (!response.ok) throw new ApiError(`Request to ${path} failed`, response.status);
  return response;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return (await (await send(path, init)).json()) as T;
}

// --- Playbooks ----------------------------------------------------
export type Provenance = "real" | "modelled" | "synthetic" | "assumption";
export type AllocationStrategy = "proportional_to_need" | "even";

export interface EvacuationPolicy {
  at_risk_threshold: number;
}
export interface ResourcePosture {
  response_teams: number;
  boats: number;
  allocation: AllocationStrategy;
}
export interface AccessPolicy {
  avoid_closed_roads: boolean;
}
export interface LeverSet {
  version: number;
  priority_region_pcodes: string[];
  activated_shelter_ids: number[];
  evacuation: EvacuationPolicy;
  resources: ResourcePosture;
  access: AccessPolicy;
}

export interface SubMetric {
  key: string;
  score: number;
  weight: number;
  provenance: Provenance;
  raw: Record<string, number | string>;
  notes: string[];
}
export interface CoverageGap {
  pcode: string;
  name: string;
  at_risk_population: number;
}
export interface ScoreResult {
  version: number;
  overall: number;
  metrics: SubMetric[];
  coverage_gaps: CoverageGap[];
  totals: Record<string, number>;
  uses_synthetic_data: boolean;
  assumptions_used: string[];
}

export interface Playbook {
  id: number;
  scenario_slug: string;
  name: string;
  description: string | null;
  levers: LeverSet;
  score_result: ScoreResult | null;
  created_at: string;
  updated_at: string;
}
export interface PlaybookCreate {
  name: string;
  description?: string | null;
  levers: LeverSet;
}
export interface PlaybookUpdate {
  name?: string;
  description?: string | null;
  levers?: LeverSet;
}
export interface RegionContext {
  pcode: string;
  name: string;
  population: number;
  at_risk_population: number;
  flood_exposed: number;
  landslide_exposed: number;
  flood_probability: number;
  landslide_probability: number;
  is_access_impaired: boolean;
}
export interface SheltersInRegions {
  ids: number[];
  total: number;
}

// --- Strategy search --------------------------------------------------------
export interface PlanBudget {
  response_teams: number;
  boats: number;
  shelters: number;
  priority_districts: number;
}
export interface OptimizeRequest {
  budget: PlanBudget;
  target_score: number;
  seed: number;
}
export type OptionRole = "lean" | "best_value" | "most_robust" | "alternative" | "baseline";
export interface StrategyOption {
  role: OptionRole;
  levers: LeverSet;
  districts: string[];
  point_score: number;
  worst_plausible: number;
  median: number;
  probability_meets_target: number;
  effort: number;
}
export interface OptimizeResult {
  options: StrategyOption[];
  baseline: StrategyOption;
  plans_evaluated: number;
  samples_per_plan: number;
  verification_samples: number;
  seed: number;
}

// --- District risk outlook ----------------------------------------------------
export type Tier = "low" | "elevated" | "high" | "extreme";
export type Hazard = "flood" | "landslide";

export interface HazardRisk {
  probability: number;
  low: number | null;
  high: number | null;
  tier: Tier;
}
export interface DistrictDay {
  date: string;
  rain_mm: number;
  rain_low: number | null;
  rain_high: number | null;
  flood: HazardRisk;
  landslide: HazardRisk;
}
export type DriverKey =
  | "recent_rain"
  | "peak_rain"
  | "wet_ground"
  | "terrain"
  | "regional_rain"
  | "season";
export interface Driver {
  key: DriverKey;
  contribution: number;
}
export interface DistrictOutlook {
  pcode: string;
  name: string;
  tier: Tier;
  leading_hazard: Hazard;
  peak_date: string;
  peak_probability: number;
  drivers: Driver[];
  days: DistrictDay[];
}
export interface RecordedLoss {
  pcode: string;
  name: string;
  deaths: number;
  missing: number;
  affected: number;
}
export interface RiskOutlook {
  mode: "live" | "replay";
  issued_at: string;
  dates: string[];
  districts: DistrictOutlook[];
  model_version: string;
  horizon_days: number;
  ensemble_members: number | null;
  source: string;
  stale: boolean;
  stale_reason: string | null;
  out_of_fold: boolean;
  recorded: RecordedLoss[];
  recorded_source: string | null;
  disclaimer: string;
}
export interface Analog {
  date: string;
  similarity: number;
  island_rain_mm: number;
  deaths: number;
  affected: number;
  worst_districts: string[];
}
export interface AnalogResponse {
  reference_date: string;
  analogs: Analog[];
}
export interface ReplayEvent {
  key: string;
  name: string;
  start: string;
  end: string;
}
export interface ReplayBounds {
  first: string;
  last: string;
  events: ReplayEvent[];
}
export interface CandidateSkill {
  average_precision: number;
  roc_auc: number;
  per_fold_ap: number[];
}
export type CandidateKey = "climatology" | "rain_threshold" | "logistic" | "trees";
export interface AlertBudgetRow {
  budget: number;
  alerts_per_district_year: number;
  hit_rate: number;
  impacts_caught: number;
  deaths_caught: number;
  baseline_hit_rate: number;
  baseline_impacts_caught: number;
  baseline_deaths_caught: number;
}
export interface HazardEvaluation {
  chosen: CandidateKey;
  positives: number;
  district_days: number;
  base_rate: number;
  candidates: Record<CandidateKey, CandidateSkill>;
  lift_over_chance: number;
  gain_over_rain_threshold: { gain: number; ci_low: number; ci_high: number };
  brier_skill: number;
  reliability: { forecast: number; observed: number; count: number }[];
  alert_budget: AlertBudgetRow[];
}
export interface ModelCard {
  version: string;
  trained_on: [number, number];
  horizon_days: number;
  tier_thresholds: Record<Hazard, [number, number, number]>;
  evaluation: {
    protocol: string;
    folds: string[];
    flood: HazardEvaluation;
    landslide: HazardEvaluation;
    case_study: {
      toll_share_in_top_4: number;
      top_landslide_districts: {
        name: string;
        probability: number;
        deaths_and_missing: number;
      }[];
    };
  };
  limitations: string[];
}
export interface RiskDistrictProps {
  pcode: string;
  name_en: string;
  name_si: string | null;
  name_ta: string | null;
}

// --- Stress test / uncertainty ------------------------------------
export type ParamClass = "real_uncertainty" | "assumption" | "synthetic_derived";
export type DistKind = "triangular" | "uniform" | "constant";

export interface Distribution {
  kind: DistKind;
  low: number;
  high: number;
  mode: number;
}
export interface UncertaintyParam {
  key: string;
  label: string;
  param_class: ParamClass;
  distribution: Distribution;
  basis: string;
  enabled: boolean;
}
export interface UncertaintyConfig {
  version: number;
  target_score: number;
  params: UncertaintyParam[];
}
export interface HistogramBin {
  start: number;
  end: number;
  count: number;
}
export interface DistributionSummary {
  mean: number;
  median: number;
  std: number;
  p05: number;
  p25: number;
  p75: number;
  p95: number;
  min: number;
  max: number;
  histogram: HistogramBin[];
}
export interface Robustness {
  worst_plausible: number;
  probability_meets_target: number;
  target_score: number;
  median: number;
}
export interface StressResult {
  version: number;
  seed: number;
  n_iterations: number;
  point_overall: number;
  overall: DistributionSummary;
  metrics: Record<string, DistributionSummary>;
  robustness: Robustness;
  config: UncertaintyConfig;
  uses_synthetic_data: boolean;
  epistemic_note: string;
}
export interface StressRun {
  id: number;
  playbook_id: number;
  scenario_slug: string;
  n_iterations: number;
  seed: number;
  created_at: string;
  result: StressResult;
}
export interface StressTestRequest {
  config?: UncertaintyConfig;
  n_iterations: number;
  seed?: number | null;
}

// --- Operational brief --------------------------------------
export interface BriefScenarioFacts {
  slug: string;
  name: string;
  hazard_type: string;
  status: string;
  event_date: string | null;
  description: string | null;
}
export interface PriorityRegionFact {
  pcode: string;
  name: string;
  population: number;
  at_risk_population: number;
  is_access_impaired: boolean;
}
export interface StrategyFacts {
  name: string;
  description: string | null;
  priority_regions: PriorityRegionFact[];
  priority_region_count: number;
  activated_shelter_count: number;
  activated_capacity: number;
  capacity_known: number;
  capacity_assumed: number;
  assumed_capacity_shelters: number;
  response_teams: number;
  boats: number;
  team_capacity: number;
  boat_capacity: number;
  response_capacity: number;
  allocation: string;
  evacuation_threshold: number;
  avoid_closed_roads: boolean;
  displacement_rate_pct: number;
}
export interface MetricFact {
  key: string;
  label: string;
  score: number;
  weight_pct: number;
  provenance: Provenance;
  raw: Record<string, number | string>;
  notes: string[];
}
export interface ScorecardFacts {
  overall: number;
  metrics: MetricFact[];
  total_at_risk: number;
  covered_at_risk: number;
  uncovered_at_risk: number;
  people_needing_shelter: number;
  coverage_gap_count: number;
}
export interface CoverageGapFact {
  pcode: string;
  name: string;
  at_risk_population: number;
}
export interface RobustnessFacts {
  point_overall: number;
  median: number;
  p05: number;
  p25: number;
  p75: number;
  p95: number;
  worst_plausible: number;
  probability_meets_target_pct: number;
  target_score: number;
  n_iterations: number;
  seed: number;
  uses_synthetic_data: boolean;
  epistemic_note: string;
  point_is_optimistic: boolean;
}
export interface BriefFacts {
  version: number;
  scenario: BriefScenarioFacts;
  strategy: StrategyFacts;
  scorecard: ScorecardFacts;
  coverage_gaps: CoverageGapFact[];
  robustness: RobustnessFacts | null;
  assumptions: string[];
  synthetic_influences: string[];
  uses_synthetic_data: boolean;
}

export type BriefSectionKey =
  | "situation"
  | "strategy"
  | "performance"
  | "tasking"
  | "risks"
  | "provenance";
export interface BriefSection {
  key: BriefSectionKey;
  title: string;
  paragraphs: string[];
  from_template: boolean;
}
export interface BriefContent {
  version: number;
  headline: string;
  sections: BriefSection[];
  generator: "llm" | "template";
}
export interface SectionGuard {
  key: string;
  ok: boolean;
  numbers_checked: number;
  offending: string[];
}
export interface GuardReport {
  ok: boolean;
  sections: SectionGuard[];
  repaired_sections: string[];
}
export interface Brief {
  id: number;
  scenario_slug: string;
  playbook_id: number;
  stress_run_id: number | null;
  generator: "llm" | "template";
  model: string | null;
  created_at: string;
  facts: BriefFacts;
  content: BriefContent;
  guard: GuardReport;
}
export interface BriefListItem {
  id: number;
  playbook_id: number;
  stress_run_id: number | null;
  generator: "llm" | "template";
  model: string | null;
  headline: string;
  created_at: string;
}
export interface BriefRequest {
  stress_run_id?: number | null;
}

// --- After-action / Learn -----------------------------------------
export type LessonSeverity = "info" | "warn" | "crit";

export interface DistrictOutcome {
  pcode: string;
  name: string;
  deaths: number;
  missing: number;
  affected: number;
  houses_destroyed: number;
  displaced: number | null;
  incident_count: number;
  has_data: boolean;
}
export interface DistrictComparison {
  pcode: string;
  name: string;
  at_risk_population: number;
  is_priority: boolean;
  predicted_rank: number;
  flood_only_rank: number;
  deaths: number;
  missing: number;
  affected: number;
  houses_destroyed: number;
  incident_count: number;
  has_data: boolean;
  impact_score: number;
  impact_rank: number;
  rank_delta: number;
  under_prioritised: boolean;
  is_blind_spot: boolean;
}
export interface AlignmentMeasure {
  spearman: number;
  label: "strong" | "moderate" | "weak" | "inverted";
  top_k: number;
  top_k_overlap: number;
  n_districts: number;
  n_with_data: number;
}
export interface StrategyImpact {
  impact_captured_pct: number;
  top_k: number;
  top_impact_prioritised: number;
  missed_high_impact: number;
}
export interface Lesson {
  key: string;
  severity: LessonSeverity;
  title: string;
  detail: string;
}
export interface AfterActionResult {
  version: number;
  scenario_slug: string;
  playbook_name: string;
  event_year: number | null;
  districts: DistrictComparison[];
  alignment: AlignmentMeasure;
  flood_only_alignment: AlignmentMeasure | null;
  outcome_source: string;
  strategy_impact: StrategyImpact;
  blind_spots: DistrictComparison[];
  worst_under_prioritised: DistrictComparison | null;
  totals: Record<string, number>;
  impact_weights: Record<string, number>;
  predicted_uses_synthetic: boolean;
  recorded_is_real: boolean;
}
export interface AssessmentGuard {
  ok: boolean;
  offending: string[];
  from_template: boolean;
}
export interface LessonsContent {
  version: number;
  assessment: string;
  lessons: Lesson[];
  generator: "llm" | "template";
  model: string | null;
  guard: AssessmentGuard;
}
export interface AfterAction {
  id: number;
  scenario_slug: string;
  playbook_id: number;
  brief_id: number | null;
  stress_run_id: number | null;
  event_year: number | null;
  generator: "llm" | "template";
  model: string | null;
  created_at: string;
  result: AfterActionResult;
  lessons: LessonsContent;
}
export interface AfterActionListItem {
  id: number;
  playbook_id: number;
  event_year: number | null;
  generator: "llm" | "template";
  alignment_label: string;
  created_at: string;
}
export interface RecordedOutcomesResponse {
  scenario_slug: string;
  event_year: number | null;
  source: string | null;
  source_url: string | null;
  is_synthetic: boolean;
  framing: string;
  /** False when no loss source covers the event; Learn then says so. */
  has_recorded_outcomes: boolean;
  no_outcomes_reason: string | null;
  districts: DistrictOutcome[];
  totals: Record<string, number>;
}
export interface AfterActionRequest {
  brief_id?: number | null;
  stress_run_id?: number | null;
}

function jsonInit(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

async function requestVoid(path: string, init?: RequestInit): Promise<void> {
  await send(path, init);
}

function scenarioPath(slug: string, suffix = ""): string {
  return `/api/v1/scenarios/${encodeURIComponent(slug)}${suffix}`;
}

export const api = {
  health: (): Promise<HealthResponse> => request<HealthResponse>("/health"),
  meta: (): Promise<MetaResponse> => request<MetaResponse>("/api/v1/meta"),
  scenarios: (): Promise<Scenario[]> => request<Scenario[]>("/api/v1/scenarios"),
  scenarioDetail: (slug: string): Promise<ScenarioDetail> =>
    request<ScenarioDetail>(scenarioPath(slug)),
  adminRegions: (slug: string, level: number): Promise<GeoFeatureCollection<AdminProps>> =>
    request<GeoFeatureCollection<AdminProps>>(scenarioPath(slug, `/admin-regions?level=${level}`)),
  hazardLayers: (slug: string, type?: string): Promise<GeoFeatureCollection<HazardProps>> =>
    request<GeoFeatureCollection<HazardProps>>(
      scenarioPath(slug, `/hazard-layers${type ? `?type=${encodeURIComponent(type)}` : ""}`),
    ),
  shelters: (slug: string): Promise<GeoFeatureCollection<ShelterProps>> =>
    request<GeoFeatureCollection<ShelterProps>>(scenarioPath(slug, "/shelters")),
  incidents: (slug: string): Promise<GeoFeatureCollection<IncidentProps>> =>
    request<GeoFeatureCollection<IncidentProps>>(scenarioPath(slug, "/incidents")),
  roads: (slug: string): Promise<GeoFeatureCollection<RoadProps>> =>
    request<GeoFeatureCollection<RoadProps>>(scenarioPath(slug, "/roads")),
  rivers: (slug: string): Promise<GeoFeatureCollection<RiverProps>> =>
    request<GeoFeatureCollection<RiverProps>>(scenarioPath(slug, "/rivers")),
  discharge: (slug: string, riverPointId?: number): Promise<DischargeResponse> =>
    request<DischargeResponse>(
      scenarioPath(slug, `/discharge${riverPointId ? `?river_point_id=${riverPointId}` : ""}`),
    ),
  currentConditions: (slug: string): Promise<CurrentConditions> =>
    request<CurrentConditions>(scenarioPath(slug, "/current-conditions")),

  // --- Playbooks ---
  playbookDefaults: (slug: string): Promise<LeverSet> =>
    request<LeverSet>(scenarioPath(slug, "/playbook-defaults")),
  playbookContext: (slug: string): Promise<RegionContext[]> =>
    request<RegionContext[]>(scenarioPath(slug, "/playbook-context")),
  sheltersInRegions: (slug: string, pcodes: string[], limit = 500): Promise<SheltersInRegions> =>
    request<SheltersInRegions>(
      scenarioPath(
        slug,
        `/shelters-in-regions?pcodes=${encodeURIComponent(pcodes.join(","))}&limit=${limit}`,
      ),
    ),
  previewScore: (slug: string, levers: LeverSet): Promise<ScoreResult> =>
    request<ScoreResult>(scenarioPath(slug, "/playbooks/preview-score"), jsonInit("POST", levers)),
  listPlaybooks: (slug: string): Promise<Playbook[]> =>
    request<Playbook[]>(scenarioPath(slug, "/playbooks")),
  getPlaybook: (slug: string, id: number): Promise<Playbook> =>
    request<Playbook>(scenarioPath(slug, `/playbooks/${id}`)),
  createPlaybook: (slug: string, body: PlaybookCreate): Promise<Playbook> =>
    request<Playbook>(scenarioPath(slug, "/playbooks"), jsonInit("POST", body)),
  updatePlaybook: (slug: string, id: number, body: PlaybookUpdate): Promise<Playbook> =>
    request<Playbook>(scenarioPath(slug, `/playbooks/${id}`), jsonInit("PUT", body)),
  deletePlaybook: (slug: string, id: number): Promise<void> =>
    requestVoid(scenarioPath(slug, `/playbooks/${id}`), { method: "DELETE" }),

  optimizePlaybooks: (slug: string, body: OptimizeRequest): Promise<OptimizeResult> =>
    request<OptimizeResult>(scenarioPath(slug, "/playbooks/optimize"), jsonInit("POST", body)),

  // --- District risk ---
  riskOutlook: (): Promise<RiskOutlook> => request<RiskOutlook>("/api/v1/risk/outlook"),
  riskAnalogs: (): Promise<AnalogResponse> => request<AnalogResponse>("/api/v1/risk/analogs"),
  riskReplay: (start: string, end: string): Promise<RiskOutlook> =>
    request<RiskOutlook>(`/api/v1/risk/replay?start=${start}&end=${end}`),
  riskReplayAnalogs: (day: string): Promise<AnalogResponse> =>
    request<AnalogResponse>(`/api/v1/risk/replay/analogs?day=${day}`),
  riskReplayBounds: (): Promise<ReplayBounds> =>
    request<ReplayBounds>("/api/v1/risk/replay/bounds"),
  riskModel: (): Promise<ModelCard> => request<ModelCard>("/api/v1/risk/model"),
  riskDistricts: (): Promise<GeoFeatureCollection<RiskDistrictProps>> =>
    request<GeoFeatureCollection<RiskDistrictProps>>("/api/v1/risk/districts"),

  // --- Stress test ---
  uncertaintyDefaults: (slug: string): Promise<UncertaintyConfig> =>
    request<UncertaintyConfig>(scenarioPath(slug, "/uncertainty-defaults")),
  stressTest: (slug: string, id: number, body: StressTestRequest): Promise<StressRun> =>
    request<StressRun>(scenarioPath(slug, `/playbooks/${id}/stress-test`), jsonInit("POST", body)),
  listStressRuns: (slug: string, id: number): Promise<StressRun[]> =>
    request<StressRun[]>(scenarioPath(slug, `/playbooks/${id}/stress-runs`)),

  // --- After-action (Learn) ---
  recordedOutcomes: (slug: string): Promise<RecordedOutcomesResponse> =>
    request<RecordedOutcomesResponse>(scenarioPath(slug, "/recorded-outcomes")),
  createAfterAction: (slug: string, id: number, body: AfterActionRequest): Promise<AfterAction> =>
    request<AfterAction>(
      scenarioPath(slug, `/playbooks/${id}/after-action`),
      jsonInit("POST", body),
    ),
  listAfterActions: (slug: string, id: number): Promise<AfterActionListItem[]> =>
    request<AfterActionListItem[]>(scenarioPath(slug, `/playbooks/${id}/after-actions`)),
  getAfterAction: (slug: string, id: number, aaId: number): Promise<AfterAction> =>
    request<AfterAction>(scenarioPath(slug, `/playbooks/${id}/after-actions/${aaId}`)),

  // --- Operational brief (Act) ---
  createBrief: (slug: string, id: number, body: BriefRequest): Promise<Brief> =>
    request<Brief>(scenarioPath(slug, `/playbooks/${id}/brief`), jsonInit("POST", body)),
  listBriefs: (slug: string, id: number): Promise<BriefListItem[]> =>
    request<BriefListItem[]>(scenarioPath(slug, `/playbooks/${id}/briefs`)),
  getBrief: (slug: string, id: number, briefId: number): Promise<Brief> =>
    request<Brief>(scenarioPath(slug, `/playbooks/${id}/briefs/${briefId}`)),
  /** Absolute URL for a server-rendered export (opened/downloaded by the browser). */
  briefExportUrl: (slug: string, id: number, briefId: number, format: "html" | "pdf"): string =>
    `${env.apiBaseUrl}${scenarioPath(slug, `/playbooks/${id}/briefs/${briefId}/export.${format}`)}`,
} as const;
