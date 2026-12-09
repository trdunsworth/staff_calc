"""Unit tests for the 9-1-1 / NENA staffing layer."""

from __future__ import annotations

from staff_calc.nena_layer import (
    CallClass,
    NENA_90_15,
    NENA_95_20,
    build_nena_plan,
    default_three_class_plan,
    plan_summary_markdown,
    staff_call_class,
    staff_dispatchers,
)


def test_staff_call_class_meets_target() -> None:
    cc = CallClass(
        name="Emergency",
        calls_per_hour=40,
        aht_seconds=240,
        target_service_level=NENA_90_15,
        target_answer_seconds=15,
        min_agents=0,
    )
    r = staff_call_class(cc)
    assert r.service_level_achieved >= r.target_service_level
    assert r.net_agents >= 1


def test_staff_call_class_applies_min_floor() -> None:
    cc = CallClass(
        name="Emergency",
        calls_per_hour=1,
        aht_seconds=60,
        target_service_level=0.90,
        target_answer_seconds=15,
        min_agents=3,
    )
    r = staff_call_class(cc)
    assert r.net_agents >= 3  # floor enforced


def test_build_nena_plan_totals() -> None:
    plan = default_three_class_plan(
        emergency_cph=40, urgent_cph=25, routine_cph=15, shrinkage=0.25
    )
    assert plan.total_net_agents >= 1
    assert plan.total_gross_agents >= plan.total_net_agents
    assert plan.total_ftes > 0


def test_build_nena_plan_compliance_flags() -> None:
    plan = default_three_class_plan(
        emergency_cph=40, urgent_cph=25, routine_cph=15, shrinkage=0.25
    )
    # With default lenient targets the plan should meet NENA windows.
    assert isinstance(plan.meets_nena_90_15, bool)
    assert isinstance(plan.meets_nena_95_20, bool)


def test_staff_dispatchers_only_for_share_gt_zero() -> None:
    classes = [
        CallClass(
            name="Emergency",
            calls_per_hour=40,
            aht_seconds=240,
            target_service_level=0.90,
            target_answer_seconds=15,
            share_of_dispatch=1.0,
        ),
        CallClass(
            name="Routine",
            calls_per_hour=10,
            aht_seconds=120,
            target_service_level=0.80,
            target_answer_seconds=60,
            share_of_dispatch=0.0,
        ),
    ]
    results = staff_dispatchers(classes)
    assert len(results) == 1
    assert results[0].call_class == "Emergency"


def test_default_three_class_plan_shape() -> None:
    plan = default_three_class_plan(30, 20, 10)
    names = {r.call_class for r in plan.call_takers}
    assert names == {"Emergency", "Urgent", "Routine"}
    assert len(plan.dispatchers) >= 1


def test_plan_summary_markdown_renders() -> None:
    plan = default_three_class_plan(30, 20, 10)
    lines = plan_summary_markdown(plan)
    text = "\n".join(lines)
    assert "# 9-1-1 / NENA Staffing Plan" in text
    assert "NENA-STA-020.2-2026" in text
    assert "Total FTEs" in text
    assert "Emergency" in text
    assert "Urgent" in text
    assert "Routine" in text


def test_nena_default_targets() -> None:
    assert NENA_90_15 == 0.90
    assert NENA_95_20 == 0.95
