"""Lessons + optional narrated assessment for an after-action review.

The structured **lessons** are deterministic (every number traces to the
analysis by construction). The short narrative **assessment** may optionally be
LLM-narrated, reusing the Phase-6 trust pipeline EXACTLY: real facts in, a
numeric-consistency guard on the output, deterministic template fallback, and it
works with no key (LLM injected/mocked in tests).
"""

from __future__ import annotations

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
from app.services.brief.guard import offending_numbers, pool_from_payload
from app.services.brief.llm import LlmClient, LlmError

log = get_logger("praxis.after_action.lessons")

CompleteFn = Callable[[str, str], Awaitable[str]]

SYSTEM_PROMPT = (
    "You are a disaster-response analyst writing the assessment line of an "
    "after-action review for a government command centre. You are given JSON FACTS "
    "already computed by Praxis. Rules, without exception:\n"
    "1. This is a PREDICTED-vs-RECORDED review. The recorded side is the ACTUAL "
    "historical event impact (DesInventar), NOT the outcome of executing any plan. "
    "Never imply the plan was executed or that these are its measured results.\n"
    "2. Every number you write MUST come from FACTS — never invent or alter one.\n"
    "3. Write 2-4 calm, plain-English sentences. No markdown, no lists."
)


def _n(value: int) -> str:
    return f"{value:,}"


def template_assessment(result: AfterActionResult) -> str:
    """Deterministic assessment paragraph (the fallback + guard baseline).

    Leads with the per-STRATEGY verdict (which differs per playbook), then adds
    the scenario-level MODEL-validation note (identical for every playbook).
    """
    a = result.alignment
    si = result.strategy_impact
    year = result.event_year
    when = f" {year}" if year else ""
    lead = (
        f'Predicted-vs-recorded review of "{result.playbook_name}" against the actual '
        f"recorded{when} impact (DesInventar historical baseline) — not the outcome of "
        f"executing the plan. This strategy prioritised districts accounting for "
        f"{si.impact_captured_pct}% of the recorded impact, covering "
        f"{si.top_impact_prioritised} of the {si.top_k} hardest-hit districts and missing "
        f"{si.missed_high_impact} with recorded impact."
    )
    # Model-validation note (scenario-level, same for every strategy).
    lead += (
        f" Separately, Praxis's at-risk MODEL (flood exposure) ranks districts {a.label} "
        f"vs recorded impact (Spearman {a.spearman}) — a property of the scenario, identical "
        f"for every strategy."
    )
    worst = result.worst_under_prioritised
    if worst is not None:
        lead += (
            f" Most notably the model under-ranked {worst.name}, which recorded "
            f"{_n(worst.deaths)} deaths — a signal to weight recorded-impact history and "
            f"landslide risk, not flood exposure alone."
        )
    return lead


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
                f"missed {si.missed_high_impact} district(s) with recorded impact."
            ),
        )
    )

    # 2. MODEL validation (scenario-level, identical for every strategy).
    align_sev = {
        "inverted": LessonSeverity.CRIT,
        "weak": LessonSeverity.WARN,
        "moderate": LessonSeverity.INFO,
        "strong": LessonSeverity.INFO,
    }[a.label]
    lessons.append(
        Lesson(
            key="model_validation",
            severity=align_sev,
            title=f"Model check (scenario-level): flood-exposure vs recorded impact — {a.label}",
            detail=(
                f"Praxis's at-risk MODEL (flood exposure) correlates {a.label} with recorded "
                f"impact (Spearman {a.spearman}); {a.top_k_overlap} of the top {a.top_k} "
                f"hardest-hit districts (of {a.n_with_data} with recorded data) were in the "
                f"model's predicted top {a.top_k}. This validates the MODEL, not this strategy — "
                f"it is identical for every playbook."
            ),
        )
    )

    worst = result.worst_under_prioritised
    if worst is not None:
        lessons.append(
            Lesson(
                key="model_mis_rank",
                severity=LessonSeverity.CRIT,
                title=f"Model blind spot: {worst.name} mis-ranked",
                detail=(
                    f"The at-risk model ranked {worst.name} #{worst.predicted_rank} of "
                    f"{a.n_districts}, but it recorded impact rank #{worst.impact_rank} "
                    f"({_n(worst.deaths)} deaths, {_n(worst.houses_destroyed)} houses destroyed, "
                    f"{_n(worst.affected)} affected) — flood exposure under-ranked real lethal "
                    f"risk."
                ),
            )
        )

    over = _ordinal_gap(result)
    if over is not None and (worst is None or over.pcode != worst.pcode):
        lessons.append(
            Lesson(
                key="over_prioritised",
                severity=LessonSeverity.WARN,
                title=f"{over.name} ranked highest at-risk but recorded lower impact",
                detail=(
                    f"{over.name} was predicted #{over.predicted_rank} at-risk but recorded "
                    f"{_n(over.deaths)} deaths (impact rank #{over.impact_rank}) — flood "
                    f"exposure did not track loss of life here."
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
                    f"{spot.name} recorded impact ({_n(spot.deaths)} deaths, "
                    f"{_n(spot.affected)} affected) but was outside the strategy's priority set."
                ),
            )
        )

    if worst is not None:
        focus = worst.name
    elif result.blind_spots:
        focus = result.blind_spots[0].name
    else:
        focus = None
    lessons.append(
        Lesson(
            key="loop_closure",
            severity=LessonSeverity.INFO,
            title="For next time",
            detail=(
                "Weight recorded-impact history — especially loss of life — alongside "
                "flood-inundation at-risk"
                + (f", so districts like {focus} are not under-weighted." if focus else ".")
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
    import json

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
    offending = offending_numbers(raw, pool)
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
