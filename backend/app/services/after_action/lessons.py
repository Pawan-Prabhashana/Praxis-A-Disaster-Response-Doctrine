"""Lessons + optional narrated assessment for an after-action review.

The structured **lessons** are deterministic (every number traces to the
analysis by construction). The short narrative **assessment** may optionally be
LLM-narrated, reusing the Phase-6 trust pipeline EXACTLY: real facts in, a
numeric-consistency guard on the output, deterministic template fallback, and it
works with no key (LLM injected/mocked in tests).
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable

from pydantic import BaseModel

from app.core.config import Settings
from app.core.logging import get_logger
from app.services.after_action.models import (
    AfterActionResult,
    DistrictComparison,
    Lesson,
    LessonSeverity,
)
from app.services.brief.guard import (
    offending_numbers,
    pool_from_payload,
    unsupported_districts,
)
from app.services.brief.llm import LlmClient, LlmError

log = get_logger("praxis.after_action.lessons")

CompleteFn = Callable[[str, str], Awaitable[str]]

SYSTEM_PROMPT = (
    "You are a disaster-response analyst writing the assessment line of an "
    "after-action review for a government command centre. You are given JSON FACTS "
    "already computed by Praxis. Rules, without exception:\n"
    "1. This is a PREDICTED-vs-RECORDED review. The recorded side is the ACTUAL "
    "historical event impact, NOT the outcome of executing any plan. "
    "Never imply the plan was executed or that these are its measured results.\n"
    "2. Every number you write MUST come from FACTS — never invent or alter one.\n"
    "3. Write 2-4 calm, plain-English sentences. No markdown, no lists."
)


def _districts(n: int) -> str:
    return f"{n} {'district' if n == 1 else 'districts'}"


def _n(value: int) -> str:
    return f"{value:,}"


def _toll(d: DistrictComparison) -> str:
    """ "84 deaths" or "234 deaths and 82 missing"."""
    deaths = f"{_n(d.deaths)} death{'' if d.deaths == 1 else 's'}"
    return f"{deaths} and {_n(d.missing)} missing" if d.missing else deaths


def template_assessment(result: AfterActionResult) -> str:
    """Deterministic assessment paragraph (the fallback and guard baseline).

    Leads with the per-strategy verdict, which differs per playbook, then the
    scenario-level check on the at-risk model, which does not.
    """
    a, flood = result.alignment, result.flood_only_alignment
    si = result.strategy_impact
    when = f" {result.event_year}" if result.event_year else ""
    out = (
        f'"{result.playbook_name}" prioritised districts that went on to record '
        f"{si.impact_captured_pct}% of the actual{when} impact, including "
        f"{si.top_impact_prioritised} of the {si.top_k} hardest hit. This compares the plan with "
        f"what happened under the real response; it is not the result of executing the plan."
    )
    if flood is not None:
        out += (
            f" Ranking districts by flood exposure alone gives a rank correlation of "
            f"{flood.spearman} with recorded impact; adding modelled landslide risk gives "
            f"{a.spearman}."
        )
    worst = result.worst_under_prioritised
    if worst is not None:
        out += (
            f" The largest miss was {worst.name}, ranked {worst.predicted_rank} of "
            f"{a.n_districts} in advance but {worst.impact_rank} by impact, with {_toll(worst)}."
        )
    return out


def _ordinal_gap(result: AfterActionResult) -> DistrictComparison | None:
    """The most over-prioritised district (highest predicted, lower recorded)."""
    candidates = [d for d in result.districts if d.has_data and d.rank_delta <= -2]
    return min(candidates, key=lambda d: (d.rank_delta, -d.predicted_rank), default=None)


def build_template_lessons(result: AfterActionResult) -> list[Lesson]:
    """Structured, numbers-traceable lessons (deterministic).

    Ordered so the per-STRATEGY verdict leads; the scenario-level MODEL check
    follows, clearly labelled as not-per-strategy.
    """
    a = result.alignment
    si = result.strategy_impact
    lessons: list[Lesson] = []

    # 1. HEADLINE — per-strategy: did THIS playbook cover where impact landed?
    strat_sev = LessonSeverity.CRIT if si.missed_high_impact > 0 else LessonSeverity.INFO
    lessons.append(
        Lesson(
            key="strategy_impact",
            severity=strat_sev,
            title=f"This strategy covered {si.impact_captured_pct}% of recorded impact",
            detail=(
                f'"{result.playbook_name}" prioritised districts accounting for '
                f"{si.impact_captured_pct}% of the recorded composite impact, including "
                f"{si.top_impact_prioritised} of the {si.top_k} hardest-hit districts, and "
                f"left out {_districts(si.missed_high_impact)} with recorded impact."
            ),
        )
    )

    # 2. The at-risk model itself (scenario-level, identical for every strategy).
    flood = result.flood_only_alignment
    severity = {"inverted": LessonSeverity.CRIT, "weak": LessonSeverity.WARN}.get(
        a.label, LessonSeverity.INFO
    )
    comparison = (
        f" Flood exposure alone scores {flood.spearman} and finds {flood.top_k_overlap}."
        if flood is not None
        else ""
    )
    lessons.append(
        Lesson(
            key="model_validation",
            severity=severity,
            title=f"At-risk model against recorded impact: {a.label} agreement",
            detail=(
                f"The multi-hazard ranking correlates with recorded impact at {a.spearman} "
                f"(Spearman) and finds {a.top_k_overlap} of the {a.top_k} hardest-hit "
                f"districts.{comparison} This checks the model, so it is the same for every "
                f"playbook."
            ),
        )
    )

    worst = result.worst_under_prioritised
    if worst is not None:
        lessons.append(
            Lesson(
                key="model_mis_rank",
                severity=LessonSeverity.CRIT,
                title=f"Model under-ranked {worst.name}",
                detail=(
                    f"{worst.name} was ranked {worst.predicted_rank} of {a.n_districts} in "
                    f"advance but {worst.impact_rank} by recorded impact: {_toll(worst)}, "
                    f"{_n(worst.houses_destroyed)} houses destroyed, {_n(worst.affected)} "
                    f"people affected."
                ),
            )
        )

    over = _ordinal_gap(result)
    if over is not None and (worst is None or over.pcode != worst.pcode):
        lessons.append(
            Lesson(
                key="over_prioritised",
                severity=LessonSeverity.WARN,
                title=f"Model over-ranked {over.name}",
                detail=(
                    f"{over.name} was ranked {over.predicted_rank} in advance but "
                    f"{over.impact_rank} by recorded impact, with {_toll(over)}."
                ),
            )
        )

    for spot in result.blind_spots[:2]:
        lessons.append(
            Lesson(
                key=f"blind_spot:{spot.pcode}",
                severity=LessonSeverity.CRIT,
                title=f"Blind spot: {spot.name} not prioritised",
                detail=(
                    f"{spot.name} recorded {_toll(spot)} and {_n(spot.affected)} people "
                    f"affected, but was outside this strategy's priority set."
                ),
            )
        )

    focus = result.blind_spots[0] if result.blind_spots else worst
    if focus is not None:
        lessons.append(
            Lesson(
                key="loop_closure",
                severity=LessonSeverity.INFO,
                title="For next time",
                detail=(
                    f"Start the next plan for this kind of event with {focus.name} in the "
                    f"priority set, and check its shelters and access routes first."
                ),
            )
        )
    return lessons


class AssessmentGuard(BaseModel):
    ok: bool
    offending: list[str] = []
    from_template: bool = True


class LessonsContent(BaseModel):
    """Lessons plus the (optionally narrated) assessment and its guard outcome."""

    version: int = 1
    assessment: str
    lessons: list[Lesson]
    generator: str = "template"  # "llm" | "template"
    model: str | None = None
    guard: AssessmentGuard = AssessmentGuard(ok=True)


def _user_prompt(result: AfterActionResult) -> str:
    return (
        "Write the assessment paragraph (2-4 sentences) from these FACTS. Preserve "
        "the predicted-vs-recorded framing; use only numbers present in FACTS.\n\n"
        f"FACTS:\n{json.dumps(result.model_dump(mode='json'))}"
    )


async def generate_lessons(
    result: AfterActionResult,
    settings: Settings,
    *,
    complete: CompleteFn | None = None,
) -> LessonsContent:
    """Template lessons always; assessment via guarded LLM when available."""
    lessons = build_template_lessons(result)
    fallback = template_assessment(result)

    call = complete
    if call is None:
        if not settings.llm_ready:
            log.info("after_action.lessons", generator="template", reason="llm_disabled")
            return LessonsContent(assessment=fallback, lessons=lessons)
        try:
            call = LlmClient(settings).complete
        except LlmError as exc:
            log.warning("after_action.llm_unavailable", error=str(exc))
            return LessonsContent(assessment=fallback, lessons=lessons)

    try:
        raw = await call(SYSTEM_PROMPT, _user_prompt(result))
    except LlmError as exc:
        log.warning("after_action.llm_failed_fallback_template", error=str(exc))
        return LessonsContent(assessment=fallback, lessons=lessons, model=settings.llm_model)

    pool = pool_from_payload(result.model_dump(mode="json"))
    facts_text = json.dumps(result.model_dump(mode="json"), ensure_ascii=False)
    offending = offending_numbers(raw, pool) + unsupported_districts(raw, facts_text)
    if offending:
        log.warning("after_action.assessment_guard_repaired", offending=offending)
        return LessonsContent(
            assessment=fallback,
            lessons=lessons,
            generator="template",
            model=settings.llm_model,
            guard=AssessmentGuard(ok=False, offending=offending, from_template=True),
        )

    log.info("after_action.lessons", generator="llm")
    return LessonsContent(
        assessment=raw.strip(),
        lessons=lessons,
        generator="llm",
        model=settings.llm_model,
        guard=AssessmentGuard(ok=True, from_template=False),
    )
