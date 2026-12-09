"""Recommended staffing picker.

Takes the output of all staffing models and produces a single consensus
recommendation.  Methods available:

* ``median``   — median agent count across models (robust to outliers)
* ``mean``     — average agent count
* ``p75``      — 75th percentile (conservative, protects against under-staffing)
* ``max``      — maximum across models (most conservative; covers every model)
* ``min``      — minimum across models (least conservative)

A hard minimum staffing floor can be applied, which is essential for 9-1-1
PSAPs where officer safety / backup coverage requires a floor regardless of
what the math says.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from typing import Dict, List

from .models import ModelResult, apply_shrinkage


@dataclass(frozen=True)
class ModelVote:
    """How one model voted on agent count."""

    name: str
    agents: int
    method: str  # e.g. "Erlang C (delay)", "Erlang B (loss)"


@dataclass(frozen=True)
class RecommendedPick:
    """A single recommended staffing level with full transparency."""

    method: str  # which picker method was used
    recommended_agents: int
    votes: List[ModelVote]
    min_floor: int
    floor_applied: bool
    shrinkage: float
    gross_agents: int
    consensus_level: float  # fraction of models within +/-1 of recommendation
    spread: int  # max - min across models
    details: Dict[str, float] = field(default_factory=dict)


def pick_agents(
    results: list[ModelResult],
    method: str = "p75",
    min_floor: int = 0,
    shrinkage: float = 0.15,
) -> RecommendedPick:
    """Pick a recommended agent count from model results.

    Parameters
    ----------
    results : list[ModelResult]
        Output from run_all_models / run_all_models_extended.
    method : str
        One of "median", "mean", "p75", "max", "min".
    min_floor : int
        Hard minimum staffing floor (e.g. 2 for a 9-1-1 PSAP).
    shrinkage : float
        Shrinkage percentage for grossing up.
    """
    if not results:
        raise ValueError("No model results to pick from.")

    votes = [
        ModelVote(name=r.name, agents=r.agents, method=r.name) for r in results
    ]
    agent_counts = sorted(v.agents for v in votes)
    n = len(agent_counts)

    if method == "median":
        base = int(statistics.median(agent_counts))
        pick_method = "Median of all models"
    elif method == "mean":
        base = int(round(statistics.mean(agent_counts)))
        pick_method = "Mean of all models"
    elif method == "p75":
        rank = int(n * 0.75)
        if rank >= n:
            rank = n - 1
        base = int(agent_counts[rank])
        pick_method = "75th percentile of all models"
    elif method == "max":
        base = int(max(agent_counts))
        pick_method = "Maximum across all models"
    elif method == "min":
        base = int(min(agent_counts))
        pick_method = "Minimum across all models"
    else:
        raise ValueError(f"Unknown picker method: {method}")

    # Apply hard minimum staffing floor.
    floor_applied = False
    if min_floor > 0 and base < min_floor:
        base = min_floor
        floor_applied = True

    gross_agents = apply_shrinkage(base, shrinkage)

    # Consensus: fraction of models within +/-1 of the recommended count.
    within_one = sum(1 for a in agent_counts if abs(a - base) <= 1)
    consensus_level = within_one / n

    spread = max(agent_counts) - min(agent_counts)

    return RecommendedPick(
        method=pick_method,
        recommended_agents=base,
        votes=votes,
        min_floor=min_floor,
        floor_applied=floor_applied,
        shrinkage=shrinkage,
        gross_agents=gross_agents,
        consensus_level=consensus_level,
        spread=spread,
        details={
            "min_agents": float(min(agent_counts)),
            "max_agents": float(max(agent_counts)),
            "median_agents": float(statistics.median(agent_counts)),
            "mean_agents": statistics.mean(agent_counts),
        },
    )


def pick_for_all_models(
    calls_per_hour: float,
    aht_seconds: float,
    avg_patience_seconds: float = 120.0,
    target_service_level: float = 0.80,
    target_answer_seconds: int = 20,
    target_blocking: float = 0.01,
    target_asa_seconds: float = 20.0,
    target_utilization: float = 0.85,
    retry_probability: float = 0.50,
    population: int = 500,
    method: str = "p75",
    min_floor: int = 0,
    shrinkage: float = 0.15,
) -> RecommendedPick:
    """Convenience: run all models then pick a recommendation."""
    from .models import run_all_models_extended

    results = run_all_models_extended(
        calls_per_hour=calls_per_hour,
        aht_seconds=aht_seconds,
        avg_patience_seconds=avg_patience_seconds,
        target_service_level=target_service_level,
        target_answer_seconds=target_answer_seconds,
        target_blocking=target_blocking,
        target_asa_seconds=target_asa_seconds,
        target_utilization=target_utilization,
        retry_probability=retry_probability,
        population=population,
        shrinkage=shrinkage,
    )
    return pick_agents(
        results=results,
        method=method,
        min_floor=min_floor,
        shrinkage=shrinkage,
    )


# ---------------------------------------------------------------------------
# Markdown rendering
# ---------------------------------------------------------------------------


def pick_summary_markdown(pick: RecommendedPick) -> list[str]:
    """Render a Markdown summary of a recommended pick."""
    lines: list[str] = []
    lines.append("# Recommended Staffing Pick")
    lines.append("")
    lines.append(f"- Method: **{pick.method}**")
    lines.append(f"- Recommended agents: **{pick.recommended_agents}**")
    lines.append(f"- Gross positions (w/ {pick.shrinkage:.0%} shrinkage): **{pick.gross_agents}**")
    lines.append(f"- Minimum floor: {pick.min_floor} (applied: {pick.floor_applied})")
    lines.append(f"- Consensus level: {pick.consensus_level:.0%} of models within ±1 agent")
    lines.append(f"- Model spread: {pick.spread} agents ({pick.details['min_agents']:.0f} – {pick.details['max_agents']:.0f})")
    lines.append("")
    lines.append("## Model votes")
    lines.append("")
    lines.append("| Model | Agents | |")
    lines.append("|---|---|---|")
    for v in pick.votes:
        marker = "  (recommended)" if v.agents == pick.recommended_agents else ""
        lines.append(f"| {v.name} | {v.agents} |{marker} |")
    lines.append("")
    lines.append("## Details")
    lines.append("")
    lines.append(f"- Min across models: {pick.details['min_agents']:.0f} agents")
    lines.append(f"- Max across models: {pick.details['max_agents']:.0f} agents")
    lines.append(f"- Median across models: {pick.details['median_agents']:.0f} agents")
    lines.append(f"- Mean across models: {pick.details['mean_agents']:.1f} agents")
    return lines
