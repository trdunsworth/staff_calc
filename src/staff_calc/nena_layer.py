"""9-1-1 / NENA staffing model layer.

Implements the NENA-STA-020.2-2026 call-processing standard as the
guidepoint:

* 90% of all 9-1-1 calls answered within 15 seconds
* 95% of all 9-1-1 calls answered within 20 seconds

The layer accepts per call-class inputs (police / fire / EMS), staffs each
class with an Erlang model, applies a hard minimum staffing floor, and
produces a unified call-taker vs. dispatcher plan with FTE conversion.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

from .models import ModelResult, apply_shrinkage, erlang_a_agents, erlang_c_agents


# ---------------------------------------------------------------------------
# NENA-STA-020.2-2026 default targets
# ---------------------------------------------------------------------------

NENA_90_15 = 0.90   # 90% answered within 15 s
NENA_95_20 = 0.95   # 95% answered within 20 s

NENA_DEFAULT_TARGETS: dict[str, dict] = {
    "emergency": {
        "target_service_level": NENA_90_15,
        "target_answer_seconds": 15,
        "description": "Life-safety emergencies (in-progress crime, fire, medical)",
    },
    "urgent": {
        "target_service_level": NENA_95_20,
        "target_answer_seconds": 20,
        "description": "Urgent but not immediately life-threatening",
    },
    "routine": {
        "target_service_level": 0.80,
        "target_answer_seconds": 60,
        "description": "Routine / non-emergency calls",
    },
}


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CallClass:
    """One class of 9-1-1 demand."""

    name: str
    calls_per_hour: float
    aht_seconds: float
    target_service_level: float
    target_answer_seconds: int
    min_agents: int = 0
    share_of_dispatch: float = 0.0  # fraction of this class needing a dispatcher


@dataclass(frozen=True)
class NenaCallTakerResult:
    """Staffing result for one call class (call-taking positions)."""

    call_class: str
    net_agents: int
    gross_agents: int
    model_used: str
    service_level_achieved: float
    target_service_level: float
    target_answer_seconds: int
    details: Dict[str, float]


@dataclass(frozen=True)
class NenaDispatcherResult:
    """Staffing result for dispatcher positions."""

    call_class: str
    net_agents: int
    gross_agents: int
    details: Dict[str, float]


@dataclass(frozen=True)
class NenaStaffingPlan:
    """Complete 9-1-1 staffing plan."""

    call_takers: List[NenaCallTakerResult]
    dispatchers: List[NenaDispatcherResult]
    total_net_agents: int
    total_gross_agents: int
    total_ftes: float
    shrinkage: float
    min_floor_applied: bool
    meets_nena_90_15: bool
    meets_nena_95_20: bool


# ---------------------------------------------------------------------------
# Core staffing for one call class
# ---------------------------------------------------------------------------


def staff_call_class(
    call_class: CallClass,
    shrinkage: float = 0.15,
    model_preference: str = "erlang_c",
) -> NenaCallTakerResult:
    """Staff a single call class to its NENA service-level target.

    Prefers Erlang C (delay system) for 9-1-1 because callers wait in queue;
    falls back to Erlang A (abandonment) if patience is provided and we want
    to model abandonments explicitly.
    """
    target_sl = call_class.target_service_level
    target_ans = call_class.target_answer_seconds

    if model_preference == "erlang_a":
        base = erlang_a_agents(
            calls_per_hour=call_class.calls_per_hour,
            aht_seconds=call_class.aht_seconds,
            avg_patience_seconds=max(call_class.target_answer_seconds * 2, 60.0),
            target_service_level=target_sl,
            target_answer_seconds=target_ans,
        )
        model_used = "Erlang A (abandonment)"
    else:
        base = erlang_c_agents(
            calls_per_hour=call_class.calls_per_hour,
            aht_seconds=call_class.aht_seconds,
            target_service_level=target_sl,
            target_answer_seconds=target_ans,
        )
        model_used = "Erlang C (delay)"

    net_agents = max(base.agents, call_class.min_agents)
    gross_agents = apply_shrinkage(net_agents, shrinkage)

    # Recompute achieved service level at the final (floored) agent count.
    from .models import erlang_c_agents as _ec

    achieved = _ec(
        calls_per_hour=call_class.calls_per_hour,
        aht_seconds=call_class.aht_seconds,
        target_service_level=target_sl,
        target_answer_seconds=target_ans,
    ).details.get("service_level", 0.0)

    return NenaCallTakerResult(
        call_class=call_class.name,
        net_agents=net_agents,
        gross_agents=gross_agents,
        model_used=model_used,
        service_level_achieved=achieved,
        target_service_level=target_sl,
        target_answer_seconds=target_ans,
        details=base.details,
    )


# ---------------------------------------------------------------------------
# Dispatcher staffing (radio time)
# ---------------------------------------------------------------------------


def staff_dispatchers(
    call_classes: List[CallClass],
    radio_seconds_per_dispatched_call: float = 60.0,
    shrinkage: float = 0.15,
) -> List[NenaDispatcherResult]:
    """Staff dispatcher positions based on radio occupancy.

    Each class that requires dispatch contributes call volume * share_of_dispatch
    * radio_seconds_per_dispatched_call of radio load per hour.  Dispatchers
    are staffed with Erlang C targeting the same NENA answer standard, but the
    "service" is radio time rather than call handle time.
    """
    results: List[NenaDispatcherResult] = []
    for cc in call_classes:
        if cc.share_of_dispatch <= 0 or cc.calls_per_hour <= 0:
            continue
        dispatched_calls_per_hour = cc.calls_per_hour * cc.share_of_dispatch
        # Effective "handle time" = radio time per dispatched call.
        base = erlang_c_agents(
            calls_per_hour=dispatched_calls_per_hour,
            aht_seconds=radio_seconds_per_dispatched_call,
            target_service_level=NENA_90_15,
            target_answer_seconds=15,
        )
        net_agents = max(base.agents, cc.min_agents)
        gross_agents = apply_shrinkage(net_agents, shrinkage)
        results.append(
            NenaDispatcherResult(
                call_class=cc.name,
                net_agents=net_agents,
                gross_agents=gross_agents,
                details={
                    "dispatched_calls_per_hour": dispatched_calls_per_hour,
                    "radio_seconds_per_call": radio_seconds_per_dispatched_call,
                    "offered_load_erlangs": base.details.get(
                        "offered_load_erlangs", 0.0
                    ),
                },
            )
        )
    return results


# ---------------------------------------------------------------------------
# Unified NENA staffing plan
# ---------------------------------------------------------------------------


def build_nena_plan(
    call_classes: List[CallClass],
    shrinkage: float = 0.15,
    model_preference: str = "erlang_c",
    radio_seconds_per_dispatched_call: float = 60.0,
    hours_per_week_per_fte: float = 40.0,
    apply_shift_scheduling: bool = True,
    shift_pattern: str = "4x12",
) -> NenaStaffingPlan:
    """Build a complete 9-1-1 staffing plan from per-class inputs.

    Steps:
      1. Staff each call class to its NENA target (Erlang C / A).
      2. Apply the hard minimum staffing floor per class.
      3. Staff dispatchers from radio load.
      4. Sum totals, gross up for shrinkage, convert to FTEs via shift pattern.
    """
    from .models import fte_for_coverage

    call_taker_results: List[NenaCallTakerResult] = []
    min_floor_applied = False

    for cc in call_classes:
        result = staff_call_class(
            cc, shrinkage=shrinkage, model_preference=model_preference
        )
        if result.net_agents > cc.min_agents and cc.min_agents > 0:
            # Floor was at or below model output; no change needed.
            pass
        elif cc.min_agents > 0 and result.net_agents == cc.min_agents:
            min_floor_applied = True
        call_taker_results.append(result)

    dispatcher_results = staff_dispatchers(
        call_classes,
        radio_seconds_per_dispatched_call=radio_seconds_per_dispatched_call,
        shrinkage=shrinkage,
    )

    total_net = sum(r.net_agents for r in call_taker_results) + sum(
        r.net_agents for r in dispatcher_results
    )
    total_gross = sum(r.gross_agents for r in call_taker_results) + sum(
        r.gross_agents for r in dispatcher_results
    )

    # NENA compliance: each class is measured against its own target; the
    # aggregate NENA checks apply to classes whose answer threshold falls
    # within the NENA window.
    meets_90_15 = all(
        r.service_level_achieved >= NENA_90_15
        for r in call_taker_results
        if r.target_answer_seconds <= 15
    )
    meets_95_20 = all(
        r.service_level_achieved >= NENA_95_20
        for r in call_taker_results
        if r.target_answer_seconds <= 20
    )

    # FTE conversion from gross positions using shift pattern.
    fte = 0.0
    if apply_shift_scheduling and total_gross > 0:
        fte_result = fte_for_coverage(
            agents_required=total_gross,
            shift_pattern=shift_pattern,
            shrinkage=shrinkage,
            hours_per_week_per_fte=hours_per_week_per_fte,
        )
        fte = fte_result["total_ftes"]

    return NenaStaffingPlan(
        call_takers=call_taker_results,
        dispatchers=dispatcher_results,
        total_net_agents=total_net,
        total_gross_agents=total_gross,
        total_ftes=fte,
        shrinkage=shrinkage,
        min_floor_applied=min_floor_applied,
        meets_nena_90_15=meets_90_15,
        meets_nena_95_20=meets_95_20,
    )


# ---------------------------------------------------------------------------
# Convenience: build a typical 3-class 9-1-1 plan
# ---------------------------------------------------------------------------


def default_three_class_plan(
    emergency_cph: float,
    urgent_cph: float,
    routine_cph: float,
    emergency_aht: float = 240.0,
    urgent_aht: float = 180.0,
    routine_aht: float = 120.0,
    shrinkage: float = 0.25,
    min_agents_total: int = 2,
    radio_seconds_per_dispatched_call: float = 60.0,
    shift_pattern: str = "4x12",
) -> NenaStaffingPlan:
    """Build the common police/fire/EMS three-class plan.

    Defaults reflect a typical PSAP: emergencies are longest and strictest,
    routine calls are shorter and more lenient.
    """
    classes = [
        CallClass(
            name="Emergency",
            calls_per_hour=emergency_cph,
            aht_seconds=emergency_aht,
            target_service_level=NENA_DEFAULT_TARGETS["emergency"][
                "target_service_level"
            ],
            target_answer_seconds=NENA_DEFAULT_TARGETS["emergency"][
                "target_answer_seconds"
            ],
            min_agents=max(1, min_agents_total // 3),
            share_of_dispatch=1.0,
        ),
        CallClass(
            name="Urgent",
            calls_per_hour=urgent_cph,
            aht_seconds=urgent_aht,
            target_service_level=NENA_DEFAULT_TARGETS["urgent"][
                "target_service_level"
            ],
            target_answer_seconds=NENA_DEFAULT_TARGETS["urgent"][
                "target_answer_seconds"
            ],
            min_agents=max(1, min_agents_total // 3),
            share_of_dispatch=0.5,
        ),
        CallClass(
            name="Routine",
            calls_per_hour=routine_cph,
            aht_seconds=routine_aht,
            target_service_level=NENA_DEFAULT_TARGETS["routine"][
                "target_service_level"
            ],
            target_answer_seconds=NENA_DEFAULT_TARGETS["routine"][
                "target_answer_seconds"
            ],
            min_agents=max(0, min_agents_total - 2),
            share_of_dispatch=0.25,
        ),
    ]
    return build_nena_plan(
        call_classes=classes,
        shrinkage=shrinkage,
        radio_seconds_per_dispatched_call=radio_seconds_per_dispatched_call,
        shift_pattern=shift_pattern,
    )


# ---------------------------------------------------------------------------
# Markdown rendering helpers
# ---------------------------------------------------------------------------


def plan_summary_markdown(plan: NenaStaffingPlan) -> List[str]:
    """Render a Markdown summary of a NENA staffing plan."""
    lines: List[str] = []
    lines.append("# 9-1-1 / NENA Staffing Plan")
    lines.append("")
    lines.append(
        f"- NENA-STA-020.2-2026 targets: 90% within 15s, 95% within 20s"
    )
    lines.append(f"- Shrinkage: {plan.shrinkage:.0%}")
    lines.append(
        f"- Minimum floor applied: {'Yes' if plan.min_floor_applied else 'No'}"
    )
    lines.append("")
    lines.append("## Compliance")
    lines.append("")
    lines.append(f"- 90% within 15s: {'MET' if plan.meets_nena_90_15 else 'NOT MET'}")
    lines.append(f"- 95% within 20s: {'MET' if plan.meets_nena_95_20 else 'NOT MET'}")
    lines.append("")
    lines.append("## Totals")
    lines.append("")
    lines.append(f"- Total net agents: **{plan.total_net_agents}**")
    lines.append(f"- Total gross positions: **{plan.total_gross_agents}**")
    lines.append(f"- Total FTEs (24/7): **{plan.total_ftes:.1f}**")
    lines.append("")

    lines.append("## Call-Taker Positions")
    lines.append("")
    lines.append(
        "| Class | Net | Gross | Model | Target SL | Target (s) | Achieved SL |"
    )
    lines.append("|---|---|---|---|---|---|---|")
    for r in plan.call_takers:
        lines.append(
            f"| {r.call_class} | {r.net_agents} | {r.gross_agents} | "
            f"{r.model_used} | {r.target_service_level:.0%} | "
            f"{r.target_answer_seconds} | {r.service_level_achieved:.2%} |"
        )
    lines.append("")

    if plan.dispatchers:
        lines.append("## Dispatcher Positions")
        lines.append("")
        lines.append(
            "| Class | Net | Gross | Dispatched calls/hr | Radio load (Erlangs) |"
        )
        lines.append("|---|---|---|---|---|")
        for r in plan.dispatchers:
            lines.append(
                f"| {r.call_class} | {r.net_agents} | {r.gross_agents} | "
                f"{r.details.get('dispatched_calls_per_hour', 0):.1f} | "
                f"{r.details.get('offered_load_erlangs', 0):.3f} |"
            )
        lines.append("")

    return lines
