"""Unit tests for the staffing models in src/staff_calc/models.py."""

from __future__ import annotations

import math

import pytest

from staff_calc.models import (
    ModelResult,
    apply_shrinkage,
    agents_to_fte,
    engset_agents,
    erlang_a_agents,
    erlang_b_agents,
    erlang_b_with_retries_agents,
    erlang_c_agents,
    erlang_c_asa_agents,
    erlang_x_agents,
    max_utilization_agents,
    mmc_queue,
    poisson_percentile_agents,
    poisson_service_level_agents,
    run_all_models,
    run_all_models_extended,
    square_root_staffing,
    fte_for_coverage,
    fte_comparison_all_patterns,
    list_shift_patterns,
    SHIFT_PATTERNS,
)


# ---------------------------------------------------------------------------
# Erlang B
# ---------------------------------------------------------------------------

def test_erlang_b_returns_int_agents() -> None:
    r = erlang_b_agents(calls_per_hour=100, aht_seconds=180, target_blocking=0.01)
    assert isinstance(r.agents, int)
    assert r.agents >= 1


def test_erlang_b_blocking_meets_target() -> None:
    r = erlang_b_agents(calls_per_hour=100, aht_seconds=180, target_blocking=0.01)
    assert r.details["blocking_probability"] <= r.details["target_blocking"]


def test_erlang_b_tighter_target_needs_more_agents() -> None:
    loose = erlang_b_agents(100, 180, target_blocking=0.10)
    strict = erlang_b_agents(100, 180, target_blocking=0.001)
    assert strict.agents >= loose.agents


# ---------------------------------------------------------------------------
# Erlang B with retries
# ---------------------------------------------------------------------------

def test_erlang_b_retries_is_at_least_as_many_as_plain_b() -> None:
    plain = erlang_b_agents(100, 180, target_blocking=0.01)
    with_retries = erlang_b_with_retries_agents(
        100, 180, target_blocking=0.01, retry_probability=0.5
    )
    assert with_retries.agents >= plain.agents


# ---------------------------------------------------------------------------
# Erlang C
# ---------------------------------------------------------------------------

def test_erlang_c_meets_service_level() -> None:
    r = erlang_c_agents(
        calls_per_hour=100,
        aht_seconds=180,
        target_service_level=0.80,
        target_answer_seconds=20,
    )
    assert r.details["service_level"] >= r.details["target_service_level"]


def test_erlang_c_requires_stability() -> None:
    # Very high load relative to any reasonable agent count still returns something
    r = erlang_c_agents(10000, 3600, target_service_level=0.80, target_answer_seconds=20)
    assert r.agents >= 1


# ---------------------------------------------------------------------------
# Erlang C by ASA
# ---------------------------------------------------------------------------

def test_erlang_c_asa_meets_target() -> None:
    r = erlang_c_asa_agents(100, 180, target_asa_seconds=20.0)
    assert r.details["average_speed_of_answer_seconds"] <= r.details[
        "target_asa_seconds"
    ]


# ---------------------------------------------------------------------------
# Erlang A
# ---------------------------------------------------------------------------

def test_erlang_a_meets_service_level() -> None:
    r = erlang_a_agents(
        calls_per_hour=100,
        aht_seconds=180,
        avg_patience_seconds=120,
        target_service_level=0.80,
        target_answer_seconds=20,
    )
    assert r.details["service_level"] >= r.details["target_service_level"]


# ---------------------------------------------------------------------------
# Erlang X
# ---------------------------------------------------------------------------

def test_erlang_x_meets_service_level() -> None:
    r = erlang_x_agents(
        calls_per_hour=100,
        aht_seconds=180,
        retry_rate=0.30,
        target_service_level=0.80,
        target_answer_seconds=20,
    )
    assert r.details["service_level"] >= r.details["target_service_level"]


# ---------------------------------------------------------------------------
# Engset
# ---------------------------------------------------------------------------

def test_engset_blocking_meets_target() -> None:
    r = engset_agents(
        calls_per_hour=50,
        aht_seconds=180,
        population=100,
        target_blocking=0.01,
    )
    assert r.details["blocking_probability"] <= r.details["target_blocking"]


def test_engset_respects_population_cap() -> None:
    r = engset_agents(
        calls_per_hour=5,
        aht_seconds=60,
        population=2,
        target_blocking=0.0001,
    )
    assert r.agents <= 2


# ---------------------------------------------------------------------------
# Max utilization
# ---------------------------------------------------------------------------

def test_max_utilization_actual_at_or_under_target() -> None:
    r = max_utilization_agents(100, 180, target_utilization=0.85)
    assert r.details["actual_utilization"] <= r.details["target_utilization"] + 1e-6


# ---------------------------------------------------------------------------
# Poisson percentile
# ---------------------------------------------------------------------------

def test_poisson_percentile_positive() -> None:
    r = poisson_percentile_agents(100, 180, percentile=0.95)
    assert r.agents >= 1


# ---------------------------------------------------------------------------
# Poisson service level
# ---------------------------------------------------------------------------

def test_poisson_service_level_meets_target() -> None:
    r = poisson_service_level_agents(100, 180, target_service_level=0.80, target_answer_seconds=20)
    assert r.details["service_level"] >= r.details["target_service_level"]


# ---------------------------------------------------------------------------
# Square-root staffing
# ---------------------------------------------------------------------------

def test_square_root_positive() -> None:
    r = square_root_staffing(100, 180, target_utilization=0.85, beta=1.0)
    assert r.agents >= 1


# ---------------------------------------------------------------------------
# M/M/c queueing
# ---------------------------------------------------------------------------

def test_mmc_stable_when_c_gt_load() -> None:
    m = mmc_queue(calls_per_hour=100, aht_seconds=180, agents=10)
    assert m["utilization"] < 1.0
    assert math.isfinite(m["average_wait_seconds"])


def test_mmc_unstable_when_c_le_load() -> None:
    m = mmc_queue(calls_per_hour=10000, aht_seconds=3600, agents=1)
    assert m["utilization"] == float("inf")


# ---------------------------------------------------------------------------
# Shrinkage
# ---------------------------------------------------------------------------

def test_apply_shrinkage_grosses_up() -> None:
    assert apply_shrinkage(100, 0.20) == 125
    assert apply_shrinkage(100, 0.0) == 100
    assert apply_shrinkage(100, 0.50) == 200


def test_agents_to_fte_shape() -> None:
    result = agents_to_fte(net_agents=20, shrinkage=0.15)
    assert result["gross_agents"] == 24
    assert result["fte"] == 24.0


# ---------------------------------------------------------------------------
# Run all models
# ---------------------------------------------------------------------------

def test_run_all_models_returns_all() -> None:
    results = run_all_models(
        calls_per_hour=100,
        aht_seconds=180,
        avg_patience_seconds=120,
        target_service_level=0.80,
        target_answer_seconds=20,
        target_blocking=0.01,
        retry_rate=0.30,
        shrinkage=0.15,
    )
    names = {r.name for r in results}
    assert "Erlang B (loss)" in names
    assert "Erlang C (delay)" in names
    assert "Erlang A (abandonment)" in names
    assert "Erlang X (retry)" in names
    assert "Square-root staffing" in names
    assert "Poisson 95th percentile" in names


def test_run_all_models_extended_count() -> None:
    results = run_all_models_extended(
        calls_per_hour=100,
        aht_seconds=180,
        avg_patience_seconds=120,
        target_service_level=0.80,
        target_answer_seconds=20,
        target_blocking=0.01,
        target_asa_seconds=20.0,
        target_utilization=0.85,
        retry_probability=0.50,
        population=500,
        shrinkage=0.15,
    )
    assert len(results) == 11


# ---------------------------------------------------------------------------
# ModelResult dataclass
# ---------------------------------------------------------------------------

def test_model_result_is_frozen() -> None:
    r = ModelResult(name="X", agents=1, details={})
    with pytest.raises(Exception):
        r.agents = 2  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Shift / FTE scheduling
# ---------------------------------------------------------------------------

def test_list_shift_patterns_returns_patterns() -> None:
    patterns = list_shift_patterns()
    assert len(patterns) >= 4
    keys = {p["key"] for p in patterns}
    assert "5x8" in keys
    assert "4x12" in keys


def test_fte_4x12_more_efficient_than_5x8_at_zero_shrinkage() -> None:
    r_4x12 = fte_for_coverage(1, "4x12", shrinkage=0.0)
    r_5x8 = fte_for_coverage(1, "5x8", shrinkage=0.0)
    assert r_4x12["total_ftes"] < r_5x8["total_ftes"]
    assert r_4x12["total_ftes"] == 4.8
    assert r_5x8["total_ftes"] == 5.0


def test_fte_grosses_up_with_shrinkage() -> None:
    r_no_shrink = fte_for_coverage(1, "4x12", shrinkage=0.0)
    r_with_shrink = fte_for_coverage(1, "4x12", shrinkage=0.15)
    assert r_with_shrink["total_ftes"] > r_no_shrink["total_ftes"]


def test_fte_scales_linearly_with_agents() -> None:
    r1 = fte_for_coverage(1, "4x12", shrinkage=0.15)
    r2 = fte_for_coverage(2, "4x12", shrinkage=0.15)
    assert r2["total_ftes"] == 2 * r1["total_ftes"]


def test_fte_comparison_sorted_by_total_ftes() -> None:
    results = fte_comparison_all_patterns(3, shrinkage=0.15)
    totals = [r["total_ftes"] for r in results]
    assert totals == sorted(totals)
    assert len(results) == len(SHIFT_PATTERNS)


def test_fte_unknown_pattern_raises() -> None:
    try:
        fte_for_coverage(1, "nonexistent_pattern")
    except ValueError:
        pass
    else:
        raise AssertionError("Expected ValueError for unknown shift pattern")
