"""Unit tests for the recommended staffing picker."""

from __future__ import annotations

from staff_calc.models import ModelResult, run_all_models_extended
from staff_calc.recommended_picker import (
    pick_agents,
    pick_for_all_models,
    pick_summary_markdown,
)


def _make_results() -> list[ModelResult]:
    return [
        ModelResult(name="Model A", agents=2, details={}),
        ModelResult(name="Model B", agents=3, details={}),
        ModelResult(name="Model C", agents=5, details={}),
        ModelResult(name="Model D", agents=5, details={}),
        ModelResult(name="Model E", agents=8, details={}),
    ]


def test_pick_median() -> None:
    pick = pick_agents(_make_results(), method="median")
    assert pick.recommended_agents == 5


def test_pick_mean() -> None:
    pick = pick_agents(_make_results(), method="mean")
    assert pick.recommended_agents == 5  # (2+3+5+5+8)/5 = 4.6 -> 5


def test_pick_p75() -> None:
    pick = pick_agents(_make_results(), method="p75")
    # sorted: [2,3,5,5,8], p75 rank = int(5*0.75)=3 -> index 3 -> 5
    assert pick.recommended_agents == 5


def test_pick_max() -> None:
    pick = pick_agents(_make_results(), method="max")
    assert pick.recommended_agents == 8


def test_pick_min() -> None:
    pick = pick_agents(_make_results(), method="min")
    assert pick.recommended_agents == 2


def test_pick_min_floor_applied() -> None:
    pick = pick_agents(_make_results(), method="min", min_floor=6)
    assert pick.recommended_agents == 6
    assert pick.floor_applied is True


def test_pick_min_floor_not_applied() -> None:
    pick = pick_agents(_make_results(), method="min", min_floor=1)
    assert pick.recommended_agents == 2
    assert pick.floor_applied is False


def test_pick_grosses_up() -> None:
    pick = pick_agents(_make_results(), method="median", shrinkage=0.20)
    # median=5, gross = ceil(5/0.8) = ceil(6.25) = 7
    assert pick.gross_agents == 7


def test_pick_consensus_level() -> None:
    pick = pick_agents(_make_results(), method="median")
    # votes within +/-1 of 5: 5,5 (2 votes); 3 is 2 away, 8 is 3 away
    assert pick.consensus_level == 0.4


def test_pick_spread() -> None:
    pick = pick_agents(_make_results(), method="median")
    assert pick.spread == 6  # 8 - 2


def test_pick_unknown_method_raises() -> None:
    try:
        pick_agents(_make_results(), method="bogus")
    except ValueError:
        pass
    else:
        raise AssertionError("Expected ValueError for unknown method")


def test_pick_for_all_models_runs() -> None:
    pick = pick_for_all_models(
        calls_per_hour=200,
        aht_seconds=300,
        method="p75",
        min_floor=2,
        shrinkage=0.15,
    )
    assert pick.recommended_agents >= 1
    assert pick.method in ("Median of all models", "Mean of all models",
                           "75th percentile of all models",
                           "Maximum across all models",
                           "Minimum across all models")


def test_pick_summary_markdown_renders() -> None:
    pick = pick_agents(_make_results(), method="median", min_floor=1, shrinkage=0.15)
    text = "\n".join(pick_summary_markdown(pick))
    assert "# Recommended Staffing Pick" in text
    assert f"Recommended agents: **{pick.recommended_agents}**" in text
    assert "Model A" in text
    assert "Model E" in text
