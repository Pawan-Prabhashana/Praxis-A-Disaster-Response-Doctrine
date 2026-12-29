"""Search for playbooks that hold up under uncertainty within a resource budget.

NSGA-II over two objectives: maximise the worst-plausible score (5th percentile
across the stress-test samples) and minimise the share of the budget used. The
result is a set of non-dominated strategies from lean to maximal, not a single
answer, because how much effort to commit is the authority's decision.

Every candidate is judged on the same random samples during the search. The
finalists are then re-scored on fresh samples, so the reported robustness does
not include the optimism of having been selected on.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pydantic import BaseModel, Field

from app.schemas.playbook import (
    AccessPolicy,
    EvacuationPolicy,
    LeverSet,
    ResourcePosture,
)
from app.services.scoring.batch import Plans, Samples, score_batch
from app.services.scoring.core import score
from app.services.scoring.gather import ScenarioFacts, build_inputs
from app.services.scoring.models import Assumptions
from app.services.scoring.stress import run_stress_test
from app.services.scoring.uncertainty import UncertaintyConfig, draw_samples

_POPULATION = 120
_GENERATIONS = 120
_SEARCH_SAMPLES = 200
_VERIFY_SAMPLES = 2000
_MAX_OPTIONS = 6
_MIN_SHARE_OF_BEST = 0.5


class Budget(BaseModel):
    """The most the plan may commit."""

    response_teams: int = Field(default=200, ge=1, le=5000)
    boats: int = Field(default=80, ge=0, le=2000)
    shelters: int = Field(default=300, ge=1, le=500)
    priority_districts: int = Field(default=8, ge=1, le=25)


class OptimizeRequest(BaseModel):
    """Budget and reproducibility settings for one search."""

    budget: Budget = Field(default_factory=Budget)
    target_score: float = Field(default=60.0, ge=0, le=100)
    seed: int = Field(default=2026, ge=0, le=2_147_483_647)


class StrategyOption(BaseModel):
    """One non-dominated strategy, ready to load into the builder."""

    role: str  # "lean" | "best_value" | "most_robust" | "alternative"
    levers: LeverSet
    districts: list[str]
    point_score: float
    worst_plausible: float
    median: float
    probability_meets_target: float
    effort: float  # 0..1 share of the budget used


class OptimizeResult(BaseModel):
    """The strategies found, plus the suggested starting plan for comparison."""

    options: list[StrategyOption]
    baseline: StrategyOption
    plans_evaluated: int
    samples_per_plan: int
    verification_samples: int
    seed: int


@dataclass(frozen=True)
class _Problem:
    """Scenario facts laid out for vectorised decoding."""

    facts: ScenarioFacts
    budget: Budget
    pool_ids: list[list[int]]  # best-first shelter ids per district
    beds: np.ndarray  # (R, K) cumulative capacity of the first k shelters
    pool_size: np.ndarray  # (R,)
    at_risk: np.ndarray  # (R,)

    @property
    def n(self) -> int:
        return len(self.at_risk)

    @property
    def genes(self) -> int:
        """Priority and shelter-intensity per district, teams, boats, evacuation."""
        return 2 * self.n + 3


def _problem(facts: ScenarioFacts, budget: Budget) -> _Problem:
    pools = [
        sorted(
            (s for s in facts.shelters.values() if s.pcode == r.pcode and s.reachable),
            key=lambda s: (-s.capacity, s.id),
        )[: budget.shelters]
        for r in facts.regions
    ]
    width = max((len(p) for p in pools), default=0) + 1
    beds = np.zeros((len(pools), width))
    for i, pool in enumerate(pools):
        totals = np.cumsum([s.capacity for s in pool]) if pool else np.empty(0)
        beds[i, 1 : len(pool) + 1] = totals
        beds[i, len(pool) + 1 :] = totals[-1] if len(totals) else 0
    return _Problem(
        facts,
        budget,
        [[s.id for s in p] for p in pools],
        beds,
        np.array([len(p) for p in pools]),
        np.array([r.at_risk for r in facts.regions]),
    )


@dataclass(frozen=True)
class _Decoded:
    priority: np.ndarray  # (C, R) bool
    shelters: np.ndarray  # (C, R) int
    teams: np.ndarray  # (C,)
    boats: np.ndarray  # (C,)
    threshold: np.ndarray  # (C,) people at risk; 0 = no evacuation


def _decode(p: _Problem, genomes: np.ndarray) -> _Decoded:
    """Map genomes in [0, 1] to feasible plans; any genome is repaired, not rejected."""
    n = p.n
    want = genomes[:, :n]
    # The strongest preferences above one half win, up to the district limit.
    rank = np.argsort(np.argsort(-want, axis=1, kind="stable"), axis=1, kind="stable")
    priority = (want > 0.5) & (rank < p.budget.priority_districts)
    intensity = np.where(priority, genomes[:, n : 2 * n], 0.0)
    shelters = np.rint(intensity * p.pool_size)
    over = shelters.sum(axis=1) / p.budget.shelters
    shelters = np.where(
        over[:, None] > 1, np.floor(shelters / np.maximum(over, 1)[:, None]), shelters
    )
    # The evacuation gene picks how many of the worst-hit districts evacuate.
    ladder = np.concatenate([[0.0], np.sort(p.at_risk)[::-1]])
    evacuate = np.floor(genomes[:, 2 * n + 2] * (n + 1)).astype(int).clip(0, n)
    return _Decoded(
        priority,
        shelters.astype(int),
        np.rint(genomes[:, 2 * n] * p.budget.response_teams),
        np.rint(genomes[:, 2 * n + 1] * p.budget.boats),
        np.floor(ladder[evacuate]),
    )


def _effort(p: _Problem, d: _Decoded) -> np.ndarray:
    parts = [d.teams / p.budget.response_teams, d.shelters.sum(axis=1) / p.budget.shelters]
    if p.budget.boats:
        parts.append(d.boats / p.budget.boats)
    return np.mean(parts, axis=0)


def _worst_plausible(p: _Problem, d: _Decoded, samples: Samples, a: Assumptions) -> np.ndarray:
    count = len(d.teams)
    evacuated = d.priority & (d.threshold[:, None] > 0) & (p.at_risk[None] >= d.threshold[:, None])
    plans = Plans(
        priority=d.priority,
        evacuated=evacuated,
        shelters_reachable=d.shelters.astype("float64"),
        shelters_cut_off=np.zeros_like(d.shelters, dtype="float64"),
        capacity_reachable=p.beds[np.arange(p.n)[None], d.shelters],
        capacity_cut_off=np.zeros_like(d.shelters, dtype="float64"),
        teams=d.teams,
        boats=d.boats,
        even_allocation=np.zeros(count, dtype=bool),
        avoid_cut_off=np.ones(count, dtype=bool),
    )
    overall, _ = score_batch(
        plans,
        samples,
        shelter_factor=a.evacuation_shelter_factor,
        rescue_factor=a.evacuation_rescue_factor,
    )
    return np.percentile(overall, 5, axis=0)


def non_dominated_rank(robust: np.ndarray, effort: np.ndarray) -> np.ndarray:
    """Pareto front index per point (0 = non-dominated): high robust, low effort."""
    no_worse = (robust[:, None] >= robust[None]) & (effort[:, None] <= effort[None])
    better = (robust[:, None] > robust[None]) | (effort[:, None] < effort[None])
    dominates = no_worse & better
    rank = np.full(len(robust), -1)
    level = 0
    while (rank < 0).any():
        active = rank < 0
        front = active & ~(dominates & active[:, None]).any(axis=0)
        rank[front] = level
        level += 1
    return rank


def _crowding(objectives: np.ndarray, rank: np.ndarray) -> np.ndarray:
    """Distance to neighbours within a front; front extremes are infinite."""
    distance = np.zeros(len(rank))
    for level in np.unique(rank):
        members = np.flatnonzero(rank == level)
        for values in objectives.T:
            order = members[np.argsort(values[members], kind="stable")]
            span = values[order[-1]] - values[order[0]]
            distance[order[[0, -1]]] = np.inf
            if span > 0 and len(order) > 2:
                distance[order[1:-1]] += (values[order[2:]] - values[order[:-2]]) / span
    return distance


def _vary(parents: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Uniform-blend crossover followed by sparse Gaussian or reset mutation."""
    mates = parents[rng.permutation(len(parents))]
    blend = rng.random(parents.shape)
    swap = rng.random(parents.shape) < 0.5
    children = np.where(swap, parents, mates)
    mixed = rng.random((len(parents), 1)) < 0.5
    children = np.where(mixed, blend * parents + (1 - blend) * mates, children)
    rate = 2.0 / parents.shape[1]
    nudge = rng.random(parents.shape) < rate
    children = np.where(nudge, children + rng.normal(0, 0.15, parents.shape), children)
    reset = rng.random(parents.shape) < rate / 2
    children = np.where(reset, rng.random(parents.shape), children)
    return children.clip(0.0, 1.0)


def _seed_population(p: _Problem, rng: np.random.Generator) -> np.ndarray:
    """Random plans plus one greedy plan per district count (worst-hit first)."""
    genomes = rng.random((_POPULATION, p.genes))
    order = np.argsort(-p.at_risk)
    for i in range(min(p.n, p.budget.priority_districts, _POPULATION // 2)):
        genomes[i, : p.n] = 0.0
        genomes[i, order[: i + 1]] = 0.9
    return genomes


def _search(
    p: _Problem, samples: Samples, a: Assumptions, rng: np.random.Generator
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Run NSGA-II; return the final population with its objectives."""

    def evaluate(genomes: np.ndarray) -> np.ndarray:
        d = _decode(p, genomes)
        return np.column_stack([_worst_plausible(p, d, samples, a), _effort(p, d)])

    population = _seed_population(p, rng)
    values = evaluate(population)
    for _ in range(_GENERATIONS):
        rank = non_dominated_rank(values[:, 0], values[:, 1])
        crowd = _crowding(values, rank)
        # Binary tournament: lower front wins, then the less crowded point.
        a_, b_ = rng.integers(0, _POPULATION, (2, _POPULATION))
        a_wins = (rank[a_] < rank[b_]) | ((rank[a_] == rank[b_]) & (crowd[a_] >= crowd[b_]))
        children = _vary(population[np.where(a_wins, a_, b_)], rng)
        merged = np.vstack([population, children])
        merged_values = np.vstack([values, evaluate(children)])
        rank = non_dominated_rank(merged_values[:, 0], merged_values[:, 1])
        crowd = _crowding(merged_values, rank)
        keep = np.lexsort((-crowd, rank))[:_POPULATION]
        population, values = merged[keep], merged_values[keep]
    front = non_dominated_rank(values[:, 0], values[:, 1]) == 0
    return population[front], values[front, 0], values[front, 1]


def _to_levers(p: _Problem, d: _Decoded, i: int) -> LeverSet:
    ids = [
        shelter_id
        for r in np.flatnonzero(d.priority[i])
        for shelter_id in p.pool_ids[r][: d.shelters[i, r]]
    ]
    return LeverSet(
        priority_region_pcodes=[p.facts.regions[r].pcode for r in np.flatnonzero(d.priority[i])],
        activated_shelter_ids=sorted(ids),
        evacuation=EvacuationPolicy(at_risk_threshold=int(d.threshold[i])),
        resources=ResourcePosture(response_teams=int(d.teams[i]), boats=int(d.boats[i])),
        access=AccessPolicy(avoid_closed_roads=True),
    )


def _verify(
    facts: ScenarioFacts,
    levers: LeverSet,
    config: UncertaintyConfig,
    budget: Budget,
    seed: int,
) -> StrategyOption:
    """Re-score one plan with the ordinary stress test on fresh samples."""
    inputs = build_inputs(facts, levers)
    stress = run_stress_test(inputs, config, n_iterations=_VERIFY_SAMPLES, seed=seed)
    used = [
        levers.resources.response_teams / budget.response_teams,
        len(levers.activated_shelter_ids) / budget.shelters,
    ]
    if budget.boats:
        used.append(levers.resources.boats / budget.boats)
    names = {r.pcode: r for r in facts.regions}
    ordered = sorted(levers.priority_region_pcodes, key=lambda c: -names[c].at_risk)
    return StrategyOption(
        role="alternative",
        levers=levers,
        districts=[names[c].name for c in ordered],
        point_score=score(inputs).overall,
        worst_plausible=stress.robustness.worst_plausible,
        median=stress.robustness.median,
        probability_meets_target=stress.robustness.probability_meets_target,
        effort=round(float(np.mean(used)), 3),
    )


def _spread(options: list[StrategyOption], limit: int) -> list[StrategyOption]:
    """Thin a front to ``limit`` plans spaced evenly along robustness."""
    if len(options) <= limit:
        return options
    scores = np.array([o.worst_plausible for o in options])
    targets = np.linspace(scores[0], scores[-1], limit)
    picks = sorted({int(np.abs(scores - t).argmin()) for t in targets})
    return [options[i] for i in picks]


def _label(options: list[StrategyOption], target: float) -> None:
    """Name the most robust plan, the best value, and the leanest that clears target."""
    top = max(options, key=lambda o: (o.worst_plausible, -o.effort))
    top.role = "most_robust"
    rest = [o for o in options if o is not top]
    if not rest:
        return
    # Best value: farthest above the straight line between the front's two ends.
    lean = min(options, key=lambda o: o.effort)
    span_e = max(top.effort - lean.effort, 1e-9)
    span_r = max(top.worst_plausible - lean.worst_plausible, 1e-9)
    knee = max(
        rest,
        key=lambda o: (o.worst_plausible - lean.worst_plausible) / span_r
        - (o.effort - lean.effort) / span_e,
    )
    knee.role = "best_value"
    clearing = [o for o in rest if o.worst_plausible >= target and o is not knee]
    if clearing:
        min(clearing, key=lambda o: o.effort).role = "lean"


def optimize(
    facts: ScenarioFacts,
    request: OptimizeRequest,
    config: UncertaintyConfig,
    baseline: LeverSet,
) -> OptimizeResult:
    """Find robust strategies for a scenario within a budget. Deterministic by seed."""
    if not facts.regions:
        raise ValueError("Scenario has no districts with exposure data")
    problem = _problem(facts, request.budget)
    empty = build_inputs(facts, LeverSet())
    samples = draw_samples(empty, config, n=_SEARCH_SAMPLES, seed=request.seed)
    rng = np.random.default_rng(request.seed)
    genomes, robust, _ = _search(problem, samples, empty.assumptions, rng)

    verify_seed = request.seed + 1
    decoded = _decode(problem, genomes)
    unique: dict[str, LeverSet] = {}
    for i in np.argsort(robust):
        if robust[i] > 0:
            levers = _to_levers(problem, decoded, int(i))
            unique[levers.model_dump_json()] = levers
    verified = sorted(
        (_verify(facts, levers, config, request.budget, verify_seed) for levers in unique.values()),
        key=lambda o: (o.worst_plausible, -o.effort),
    )
    # Fresh samples can reorder near-ties, so keep only what is still undominated.
    if verified:
        rank = non_dominated_rank(
            np.array([o.worst_plausible for o in verified]), np.array([o.effort for o in verified])
        )
        verified = [o for o, r in zip(verified, rank, strict=True) if r == 0]
    # Plans far below the best are on the front only because they cost nothing.
    if verified:
        floor = _MIN_SHARE_OF_BEST * verified[-1].worst_plausible
        verified = [o for o in verified if o.worst_plausible >= floor]
    options = _spread(verified, _MAX_OPTIONS)
    if options:
        _label(options, request.target_score)
    return OptimizeResult(
        options=options,
        baseline=_verify(facts, baseline, config, request.budget, verify_seed),
        plans_evaluated=_POPULATION * (_GENERATIONS + 1),
        samples_per_plan=_SEARCH_SAMPLES,
        verification_samples=_VERIFY_SAMPLES,
        seed=request.seed,
    )
