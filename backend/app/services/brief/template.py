"""Deterministic brief template.

Renders a complete, professional brief from ``BriefFacts`` alone — no LLM. This
is BOTH the no-key fallback path and the per-section source the numeric guard
uses to repair any LLM section that fails validation. Every number here comes
straight from the facts, so it is correct by construction.
"""

from __future__ import annotations

from app.services.brief.content import (
    SECTION_ORDER,
    SECTION_TITLES,
    BriefContent,
    BriefSection,
    SectionKey,
)
from app.services.brief.facts import BriefFacts


def _n(value: float | int) -> str:
    """Format an integer-valued number with thousands separators."""
    return f"{round(value):,}"


def _count(value: float | int, noun: str) -> str:
    """A number with its noun, in the singular or plural."""
    return f"{_n(value)} {noun}{'' if round(value) == 1 else 's'}"


def _allocation(facts: BriefFacts) -> str:
    even = facts.strategy.allocation == "even"
    return "shared equally between districts" if even else "shared in proportion to need"


def _score(value: float) -> str:
    """A score formatted to one decimal (matches how facts store scores)."""
    return f"{value:.1f}"


def _join_regions(facts: BriefFacts) -> str:
    names = [r.name for r in facts.strategy.priority_regions]
    if not names:
        return "no districts"
    return ", ".join(names)


def _situation(facts: BriefFacts) -> list[str]:
    s = facts.scenario
    when = f" ({s.event_date.isoformat()})" if s.event_date else ""
    paras = [
        f"{s.name}{when} is a {s.hazard_type} event. An estimated "
        f"{_n(facts.scorecard.total_at_risk)} people are at risk: those inside the observed "
        f"flood extent, plus those on landslide-prone slopes weighted by modelled landslide "
        f"probability."
    ]
    if s.description:
        paras.append(s.description)
    return paras


def _strategy(facts: BriefFacts) -> list[str]:
    st = facts.strategy
    sc = facts.scorecard
    paras = [
        f"This brief recommends the “{st.name}” strategy. It prioritises "
        f"{_count(st.priority_region_count, 'district')} ({_join_regions(facts)}), covering "
        f"{_n(sc.covered_at_risk)} of the {_n(sc.total_at_risk)} people at risk.",
        f"It opens {_count(st.activated_shelter_count, 'shelter')} with an estimated "
        f"{_n(st.activated_capacity)} spaces, supported by "
        f"{_count(st.response_teams, 'response team')} and {_count(st.boats, 'boat')}, "
        f"{_allocation(facts)}.",
    ]
    if st.description:
        paras.append(st.description)
    return paras


def _performance(facts: BriefFacts) -> list[str]:
    sc = facts.scorecard
    metric_bits = ", ".join(
        f"{m.label} {_score(m.score)}/100 (weight {m.weight_pct}%)" for m in sc.metrics
    )
    paras = [
        f"On the deterministic scorecard the strategy scores {_score(sc.overall)}/100: "
        f"{metric_bits}."
    ]
    r = facts.robustness
    if r is not None:
        paras.append(
            f"Under modeled uncertainty ({_n(r.n_iterations)} Monte Carlo iterations, "
            f"seed {r.seed}) the overall score spans {_score(r.p05)}-{_score(r.p95)} "
            f"(90% band) around a median of {_score(r.median)}. The worst-plausible outcome "
            f"(5th percentile) is {_score(r.worst_plausible)}, and the strategy meets the "
            f"target of {r.target_score} in {r.probability_meets_target_pct}% of modeled "
            f"conditions."
        )
        note = (
            "This is modeled (epistemic) uncertainty from documented parameter distributions, "
            "not measured forecast spread."
        )
        if r.point_is_optimistic:
            note += (
                f" Note the deterministic point score ({_score(r.point_overall)}) sits above "
                f"the median under uncertainty, so treat it as optimistic."
            )
        paras.append(note)
    return paras


def _tasking(facts: BriefFacts) -> list[str]:
    st = facts.strategy
    paras: list[str] = []
    if st.priority_regions:
        lines = [
            f"{r.name}: {_n(r.at_risk_population)} at risk"
            + (", mostly landslide" if r.landslide_exposed > r.flood_exposed else "")
            + (", road access impaired" if r.is_access_impaired else "")
            for r in st.priority_regions
        ]
        paras.append("Priority districts for tasking: " + "; ".join(lines) + ".")
    paras.append(
        f"Open {_count(st.activated_shelter_count, 'shelter')} (about "
        f"{_n(st.activated_capacity)} spaces) and deploy {_count(st.response_teams, 'team')} and "
        f"{_count(st.boats, 'boat')}, {_allocation(facts)}."
    )
    evacuated = [r.name for r in st.priority_regions if r.is_evacuated]
    evac = (
        f"Evacuate early in {', '.join(evacuated)} (at least {_n(st.evacuation_threshold)} "
        f"people at risk)."
        if evacuated
        else "This plan orders no early evacuation."
    )
    access = (
        " Shelters behind inferred road closures stay shut."
        if st.avoid_closed_roads
        else " Shelters behind inferred road closures are opened as well, in case the closures "
        "prove less severe."
    )
    paras.append(evac + access)
    return paras


def _risks(facts: BriefFacts) -> list[str]:
    paras: list[str] = []
    gaps = facts.coverage_gaps
    if gaps:
        top = gaps[:5]
        bits = ", ".join(f"{g.name} ({_n(g.at_risk_population)})" for g in top)
        paras.append(
            f"{_count(facts.scorecard.coverage_gap_count, 'other district')} with people at risk "
            f"{'is' if facts.scorecard.coverage_gap_count == 1 else 'are'} not prioritised, "
            f"leaving {_n(facts.scorecard.uncovered_at_risk)} people uncovered. "
            f"Largest gaps: {bits}."
        )
    else:
        paras.append("No at-risk districts are left outside the priority set.")
    if facts.synthetic_influences:
        paras.append("Data caution: " + " ".join(facts.synthetic_influences))
    return paras


def _provenance(facts: BriefFacts) -> list[str]:
    paras = ["Assumptions: " + " ".join(facts.assumptions)]
    if facts.synthetic_influences:
        paras.append("Inferred data: " + " ".join(facts.synthetic_influences))
    if facts.robustness is not None:
        paras.append(
            f"Robustness figures are reproducible from seed {facts.robustness.seed} over "
            f"{_n(facts.robustness.n_iterations)} iterations. {facts.robustness.epistemic_note}"
        )
    paras.append(
        "Praxis is a research project. This brief is a planning aid, not an official order or "
        "warning. Check it against current reports before acting on it."
    )
    return paras


_BUILDERS = {
    SectionKey.SITUATION: _situation,
    SectionKey.STRATEGY: _strategy,
    SectionKey.PERFORMANCE: _performance,
    SectionKey.TASKING: _tasking,
    SectionKey.RISKS: _risks,
    SectionKey.PROVENANCE: _provenance,
}


def template_headline(facts: BriefFacts) -> str:
    return f"Operational brief: {facts.strategy.name}"


def render_section(key: SectionKey, facts: BriefFacts) -> BriefSection:
    """Render one section from facts alone (used for fallback and guard repair)."""
    return BriefSection(
        key=key,
        title=SECTION_TITLES[key],
        paragraphs=_BUILDERS[key](facts),
        from_template=True,
    )


def render_template_brief(facts: BriefFacts) -> BriefContent:
    """Render the complete brief deterministically from facts (no LLM)."""
    return BriefContent(
        headline=template_headline(facts),
        sections=[render_section(key, facts) for key in SECTION_ORDER],
        generator="template",
    )
