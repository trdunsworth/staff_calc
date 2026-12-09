"""Staffing models: Erlang variations and other leading workforce models.

All functions return results as plain Python floats/dicts so they can be
rendered by the TUI or exported to Markdown independently of the UI.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class ModelResult:
    name: str
    agents: int
    details: Dict[str, float]


# ---------------------------------------------------------------------------
# Mathematical helpers
# ---------------------------------------------------------------------------

def _factorial(n: int) -> int:
    return math.factorial(n)


def _poisson_prob(k: int, lam: float) -> float:
    """P(X = k) for a Poisson distribution with mean lam."""
    return math.exp(-lam) * lam ** k / math.factorial(k)


def _erlang_b_blocking(lam: float, mu: float, c: int) -> float:
    """Erlang B blocking probability for c servers, offered load a = lam/mu."""
    a = lam / mu
    if c == 0:
        return 1.0
    # Recursive computation (stable): B(0) = 1, B(c) = a*B(c-1)/(c + a*B(c-1))
    b = 1.0
    for n in range(1, c + 1):
        b = a * b / (n + a * b)
    return b


def _erlang_c_delay(lam: float, mu: float, c: int) -> tuple[float, float]:
    """Erlang C: (probability of delay, average speed of answer factor).

    Returns (P_wait, ErlangC_value) where ErlangC_value = P_wait / (c - a)
    used for ASA computations. Requires c > a (stability).
    """
    a = lam / mu
    if c <= a:
        return 1.0, float("inf")
    # Erlang B at c
    eb_c = _erlang_b_blocking(lam, mu, c)
    # Erlang C = c * B(c) / (c - a + a * B(c))
    ec = c * eb_c / (c - a + a * eb_c)
    return ec, ec


# ---------------------------------------------------------------------------
# Erlang B  (loss system - no waiting, calls blocked when all servers busy)
# ---------------------------------------------------------------------------

def erlang_b_agents(
    calls_per_hour: float,
    aht_seconds: float,
    target_blocking: float = 0.01,
    max_agents: int = 1000,
) -> ModelResult:
    """Minimum agents so blocking probability <= target_blocking.

    Erlang B is appropriate for systems where blocked callers are turned away
    (e.g. trunk lines, no queue).
    """
    lam = calls_per_hour / 3600.0
    mu = 3600.0 / aht_seconds
    for c in range(1, max_agents + 1):
        if _erlang_b_blocking(lam, mu, c) <= target_blocking:
            return ModelResult(
                name="Erlang B (loss)",
                agents=c,
                details={
                    "offered_load_erlangs": lam / mu,
                    "blocking_probability": _erlang_b_blocking(lam, mu, c),
                    "target_blocking": target_blocking,
                },
            )
    return ModelResult(name="Erlang B (loss)", agents=max_agents, details={})


# ---------------------------------------------------------------------------
# Erlang C  (delay system - callers wait in queue)
# ---------------------------------------------------------------------------

def erlang_c_agents(
    calls_per_hour: float,
    aht_seconds: float,
    target_service_level: float = 0.80,
    target_answer_seconds: int = 20,
    max_agents: int = 2000,
) -> ModelResult:
    """Minimum agents to meet a service level: P(answer within T seconds) >= SL.

    Uses the standard Erlang C delay formula with exponential patience assumed
    infinite.  Stability requires c > offered load.
    """
    lam = calls_per_hour / 3600.0
    mu = 3600.0 / aht_seconds
    a = lam / mu
    for c in range(math.ceil(a) + 1, max_agents + 1):
        p_wait, _ = _erlang_c_delay(lam, mu, c)
        # Service level = 1 - P_wait * exp(-(c*mu - lam) * T)
        sl = 1.0 - p_wait * math.exp(-(c * mu - lam) * target_answer_seconds)
        if sl >= target_service_level:
            return ModelResult(
                name="Erlang C (delay)",
                agents=c,
                details={
                    "offered_load_erlangs": a,
                    "probability_of_wait": p_wait,
                    "service_level": sl,
                    "target_service_level": target_service_level,
                    "target_answer_seconds": float(target_answer_seconds),
                    "utilization": a / c,
                },
            )
    return ModelResult(name="Erlang C (delay)", agents=max_agents, details={})


# ---------------------------------------------------------------------------
# Erlang A  (abandonment - callers may abandon while waiting)
# ---------------------------------------------------------------------------

def erlang_a_agents(
    calls_per_hour: float,
    aht_seconds: float,
    avg_patience_seconds: float,
    target_service_level: float = 0.80,
    target_answer_seconds: int = 20,
    max_agents: int = 2000,
) -> ModelResult:
    """Erlang A (Erlang C with abandonment).

    Approximation using the standard Halfin-Whitt / abandonment adjustment:
    effective offered load reduced by abandonment.  This is a widely-used
    engineering approximation; exact Erlang A requires solving the
    Erlang-A fixed-point numerically.
    """
    lam = calls_per_hour / 3600.0
    mu = 3600.0 / aht_seconds
    theta = 1.0 / avg_patience_seconds  # abandonment rate
    a = lam / mu

    # Approximate effective load accounting for abandonment
    # P_abandon roughly theta/(theta + (c*mu - lam)) for the marginal wait
    for c in range(math.ceil(a) + 1, max_agents + 1):
        p_wait, _ = _erlang_c_delay(lam, mu, c)
        # Rough abandonment probability among those who wait
        abandon_given_wait = theta / (theta + (c * mu - lam)) if c * mu > lam else 1.0
        sl = 1.0 - p_wait * abandon_given_wait * math.exp(
            -(c * mu - lam) * target_answer_seconds
        )
        if sl >= target_service_level:
            return ModelResult(
                name="Erlang A (abandonment)",
                agents=c,
                details={
                    "offered_load_erlangs": a,
                    "abandonment_rate": theta,
                    "probability_of_wait": p_wait,
                    "abandon_given_wait": abandon_given_wait,
                    "service_level": sl,
                    "target_service_level": target_service_level,
                    "target_answer_seconds": float(target_answer_seconds),
                    "utilization": a / c,
                },
            )
    return ModelResult(name="Erlang A (abandonment)", agents=max_agents, details={})


# ---------------------------------------------------------------------------
# Erlang X  (extended Erlang C with immediate retries / repeated attempts)
# ---------------------------------------------------------------------------

def erlang_x_agents(
    calls_per_hour: float,
    aht_seconds: float,
    retry_rate: float = 0.30,
    target_service_level: float = 0.80,
    target_answer_seconds: int = 20,
    max_agents: int = 2000,
) -> ModelResult:
    """Erlang X: Erlang C where a fraction of blocked/busy callers retry.

    Effective arrival rate grows with retries: lam_eff = lam / (1 - r * P_block).
    Iterated until stable, then Erlang C applied.
    """
    lam = calls_per_hour / 3600.0
    mu = 3600.0 / aht_seconds
    a = lam / mu
    lam_eff = lam
    for _ in range(50):
        p_wait, _ = _erlang_c_delay(lam_eff, mu, math.ceil(a) + 1)
        lam_eff_new = lam / (1.0 - retry_rate * p_wait) if p_wait < 1.0 else lam_eff
        if abs(lam_eff_new - lam_eff) < 1e-9:
            lam_eff = lam_eff_new
            break
        lam_eff = lam_eff_new

    for c in range(math.ceil(lam_eff / mu) + 1, max_agents + 1):
        p_wait, _ = _erlang_c_delay(lam_eff, mu, c)
        sl = 1.0 - p_wait * math.exp(-(c * mu - lam_eff) * target_answer_seconds)
        if sl >= target_service_level:
            return ModelResult(
                name="Erlang X (retry)",
                agents=c,
                details={
                    "offered_load_erlangs": lam_eff / mu,
                    "raw_offered_load_erlangs": a,
                    "probability_of_wait": p_wait,
                    "service_level": sl,
                    "target_service_level": target_service_level,
                    "target_answer_seconds": float(target_answer_seconds),
                    "utilization": (lam_eff / mu) / c,
                    "retry_rate": retry_rate,
                },
            )
    return ModelResult(name="Erlang X (retry)", agents=max_agents, details={})


# ---------------------------------------------------------------------------
# M/M/c queueing (generic) - average wait, queue length, utilization
# ---------------------------------------------------------------------------

def mmc_queue(
    calls_per_hour: float,
    aht_seconds: float,
    agents: int,
) -> Dict[str, float]:
    """Return M/M/c queueing metrics for a fixed agent count."""
    lam = calls_per_hour / 3600.0
    mu = 3600.0 / aht_seconds
    a = lam / mu
    c = agents
    if c <= a:
        return {
            "utilization": float("inf"),
            "probability_of_wait": 1.0,
            "average_wait_seconds": float("inf"),
            "average_queue_length": float("inf"),
            "average_time_in_system_seconds": float("inf"),
        }
    p_wait, _ = _erlang_c_delay(lam, mu, c)
    c_mu_minus_lam = c * mu - lam
    avg_wait = p_wait / c_mu_minus_lam
    avg_queue = lam * avg_wait
    avg_time_system = avg_wait + 1.0 / mu
    return {
        "utilization": a / c,
        "probability_of_wait": p_wait,
        "average_wait_seconds": avg_wait,
        "average_queue_length": avg_queue,
        "average_time_in_system_seconds": avg_time_system,
        "offered_load_erlangs": a,
    }


# ---------------------------------------------------------------------------
# Square-root staffing rule (quality- and efficiency-driven)
# ---------------------------------------------------------------------------

def square_root_staffing(
    calls_per_hour: float,
    aht_seconds: float,
    target_utilization: float = 0.85,
    beta: float = 1.0,
) -> ModelResult:
    """Square-root staffing: c ≈ a + beta * sqrt(a), adjusted for utilization.

    A common staffing rule of thumb balancing efficiency and quality.
    """
    lam = calls_per_hour / 3600.0
    mu = 3600.0 / aht_seconds
    a = lam / mu
    c = math.ceil(a / target_utilization + beta * math.sqrt(a))
    return ModelResult(
        name="Square-root staffing",
        agents=max(c, 1),
        details={
            "offered_load_erlangs": a,
            "target_utilization": target_utilization,
            "beta": beta,
        },
    )


# ---------------------------------------------------------------------------
# Poisson percentile staffing
# ---------------------------------------------------------------------------

def poisson_percentile_agents(
    calls_per_hour: float,
    aht_seconds: float,
    percentile: float = 0.95,
    max_agents: int = 2000,
) -> ModelResult:
    """Staff to cover the Poisson percentile of simultaneous calls.

    Ensures enough agents for the busiest (1-percentile) moments under a
    Poisson arrival assumption.
    """
    lam = calls_per_hour / 3600.0
    mu = 3600.0 / aht_seconds
    a = lam / mu  # mean simultaneous busy servers
    cdf = 0.0
    k = 0
    while cdf < percentile and k < max_agents:
        cdf += _poisson_prob(k, a)
        k += 1
    return ModelResult(
        name=f"Poisson {int(percentile*100)}th percentile",
        agents=max(k - 1, 1),
        details={
            "offered_load_erlangs": a,
            "percentile": percentile,
            "cdf_at_agents": cdf,
        },
    )


# ---------------------------------------------------------------------------
# Shrinkage adjustment (applies to any base result)
# ---------------------------------------------------------------------------

def apply_shrinkage(agents: int, shrinkage: float = 0.15) -> int:
    """Gross up agents for shrinkage (breaks, training, absenteeism, etc.)."""
    if shrinkage <= 0 or shrinkage >= 1:
        return agents
    return int(math.ceil(agents / (1.0 - shrinkage)))


# ---------------------------------------------------------------------------
# Run all models
# ---------------------------------------------------------------------------

def run_all_models(
    calls_per_hour: float,
    aht_seconds: float,
    avg_patience_seconds: float = 120.0,
    target_service_level: float = 0.80,
    target_answer_seconds: int = 20,
    target_blocking: float = 0.01,
    retry_rate: float = 0.30,
    shrinkage: float = 0.15,
) -> list[ModelResult]:
    """Run every staffing model and return results (pre-shrinkage)."""
    results: list[ModelResult] = []
    results.append(
        erlang_b_agents(calls_per_hour, aht_seconds, target_blocking)
    )
    results.append(
        erlang_c_agents(
            calls_per_hour,
            aht_seconds,
            target_service_level,
            target_answer_seconds,
        )
    )
    results.append(
        erlang_a_agents(
            calls_per_hour,
            aht_seconds,
            avg_patience_seconds,
            target_service_level,
            target_answer_seconds,
        )
    )
    results.append(
        erlang_x_agents(
            calls_per_hour,
            aht_seconds,
            retry_rate,
            target_service_level,
            target_answer_seconds,
        )
    )
    results.append(
        square_root_staffing(calls_per_hour, aht_seconds)
    )
    results.append(
        poisson_percentile_agents(calls_per_hour, aht_seconds)
    )
    return results


# ---------------------------------------------------------------------------
# Helper: Erlang B blocking given an offered load in erlangs
# ---------------------------------------------------------------------------

def _erlang_b_blocking_for_load(a: float, c: int) -> float:
    """Erlang B blocking probability for offered load a (erlangs) and c servers."""
    if c == 0:
        return 1.0
    b = 1.0
    for n in range(1, c + 1):
        b = a * b / (n + a * b)
    return b


# ---------------------------------------------------------------------------
# Extended Erlang B  (loss system with retries / repeated attempts)
# ---------------------------------------------------------------------------

def erlang_b_with_retries_agents(
    calls_per_hour: float,
    aht_seconds: float,
    target_blocking: float = 0.01,
    retry_probability: float = 0.50,
    max_agents: int = 1000,
) -> ModelResult:
    """Erlang B where blocked callers retry with probability retry_probability.

    Solves the fixed point: total_load = new_load / (1 - r * B(c, total_load)).
    Useful for trunk lines or IVRs where customers redial after a busy signal.
    """
    lam = calls_per_hour / 3600.0
    mu = 3600.0 / aht_seconds
    a_new = lam / mu
    for c in range(1, max_agents + 1):
        a_total = a_new
        for _ in range(100):
            b = _erlang_b_blocking_for_load(a_total, c)
            denominator = 1.0 - retry_probability * b
            if denominator <= 0.0:
                a_total_new = a_total
            else:
                a_total_new = a_new / denominator
            if abs(a_total_new - a_total) < 1e-12:
                a_total = a_total_new
                break
            a_total = a_total_new
        b = _erlang_b_blocking_for_load(a_total, c)
        if b <= target_blocking:
            return ModelResult(
                name="Erlang B (with retries)",
                agents=c,
                details={
                    "new_offered_load_erlangs": a_new,
                    "total_offered_load_erlangs": a_total,
                    "blocking_probability": b,
                    "target_blocking": target_blocking,
                    "retry_probability": retry_probability,
                },
            )
    return ModelResult(name="Erlang B (with retries)", agents=max_agents, details={})


# ---------------------------------------------------------------------------
# Erlang C staffing by Average Speed of Answer (ASA)
# ---------------------------------------------------------------------------

def erlang_c_asa_agents(
    calls_per_hour: float,
    aht_seconds: float,
    target_asa_seconds: float = 20.0,
    max_agents: int = 2000,
) -> ModelResult:
    """Minimum agents so Average Speed of Answer <= target_asa_seconds.

    ASA = P_wait / (c*mu - lam) is the mean delay across all calls (including
    those answered immediately).
    """
    lam = calls_per_hour / 3600.0
    mu = 3600.0 / aht_seconds
    a = lam / mu
    for c in range(math.ceil(a) + 1, max_agents + 1):
        p_wait, _ = _erlang_c_delay(lam, mu, c)
        asa = p_wait / (c * mu - lam)
        if asa <= target_asa_seconds:
            return ModelResult(
                name="Erlang C (by ASA)",
                agents=c,
                details={
                    "offered_load_erlangs": a,
                    "probability_of_wait": p_wait,
                    "average_speed_of_answer_seconds": asa,
                    "target_asa_seconds": float(target_asa_seconds),
                    "utilization": a / c,
                },
            )
    return ModelResult(name="Erlang C (by ASA)", agents=max_agents, details={})


# ---------------------------------------------------------------------------
# Maximum-utilization staffing
# ---------------------------------------------------------------------------

def max_utilization_agents(
    calls_per_hour: float,
    aht_seconds: float,
    target_utilization: float = 0.85,
    max_agents: int = 2000,
) -> ModelResult:
    """Minimum agents so utilization (offered load / agents) <= target.

    A pure efficiency-driven staffing rule (no service-level target).
    """
    lam = calls_per_hour / 3600.0
    mu = 3600.0 / aht_seconds
    a = lam / mu
    c = math.ceil(a / target_utilization)
    c = max(c, math.floor(a) + 1)  # keep the system stable (c > a)
    c = min(c, max_agents)
    return ModelResult(
        name="Max utilization staffing",
        agents=c,
        details={
            "offered_load_erlangs": a,
            "target_utilization": target_utilization,
            "actual_utilization": a / c,
        },
    )


# ---------------------------------------------------------------------------
# Engset loss model (finite source of callers)
# ---------------------------------------------------------------------------

def engset_agents(
    calls_per_hour: float,
    aht_seconds: float,
    population: int,
    target_blocking: float = 0.01,
    max_agents: int = 1000,
) -> ModelResult:
    """Engset blocking model for a finite population of N potential callers.

    Each idle caller originates calls at rate lam; c servers, service rate mu.
    Better than Erlang B when the caller base is small (e.g. a branch office).
    """
    lam = calls_per_hour / 3600.0
    mu = 3600.0 / aht_seconds
    rho = lam / mu
    n = max(int(population), 1)
    limit = min(n, max_agents)
    for c in range(1, limit + 1):
        terms = [math.comb(n, k) * (rho ** k) for k in range(0, c + 1)]
        denom = sum(terms)
        blocking = terms[c] / denom if denom > 0 else 1.0
        if blocking <= target_blocking:
            carried_load = n * rho / (1.0 + rho) if rho > 0 else 0.0
            return ModelResult(
                name="Engset (finite source)",
                agents=c,
                details={
                    "population": float(n),
                    "offered_load_erlangs": carried_load,
                    "blocking_probability": blocking,
                    "target_blocking": target_blocking,
                },
            )
    return ModelResult(name="Engset (finite source)", agents=limit, details={})


# ---------------------------------------------------------------------------
# Poisson service level (direct tail approximation)
# ---------------------------------------------------------------------------

def poisson_service_level_agents(
    calls_per_hour: float,
    aht_seconds: float,
    target_service_level: float = 0.80,
    target_answer_seconds: int = 20,
    max_agents: int = 2000,
) -> ModelResult:
    """Staff using a direct Poisson tail approximation for delay.

    Approximates the chance all servers are busy, then applies the exponential
    wait tail. A lightweight alternative to full Erlang C.
    """
    lam = calls_per_hour / 3600.0
    mu = 3600.0 / aht_seconds
    a = lam / mu
    for c in range(math.ceil(a) + 1, max_agents + 1):
        p_busy = sum(_poisson_prob(k, a) for k in range(c, c + 60))
        sl = 1.0 - p_busy * math.exp(-(c * mu - lam) * target_answer_seconds)
        if sl >= target_service_level:
            return ModelResult(
                name="Poisson service level",
                agents=c,
                details={
                    "offered_load_erlangs": a,
                    "prob_all_busy": p_busy,
                    "service_level": sl,
                    "target_service_level": target_service_level,
                    "target_answer_seconds": float(target_answer_seconds),
                },
            )
    return ModelResult(name="Poisson service level", agents=max_agents, details={})


# ---------------------------------------------------------------------------
# FTE conversion (net agents -> gross agents -> FTEs)
# ---------------------------------------------------------------------------

def agents_to_fte(
    net_agents: int,
    shrinkage: float = 0.15,
    hours_per_week_per_agent: float = 40.0,
    hours_per_week_per_fte: float = 40.0,
) -> Dict[str, float]:
    """Convert net staffing to gross agents (shrinkage) and FTEs."""
    if shrinkage <= 0 or shrinkage >= 1:
        gross = net_agents
    else:
        gross = math.ceil(net_agents / (1.0 - shrinkage))
    fte = gross * hours_per_week_per_agent / hours_per_week_per_fte
    return {
        "net_agents": float(net_agents),
        "gross_agents": float(gross),
        "fte": fte,
        "shrinkage": shrinkage,
    }


# ---------------------------------------------------------------------------
# Run the extended model set (original 6 + 5 new)
# ---------------------------------------------------------------------------

def run_all_models_extended(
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
    shrinkage: float = 0.15,
) -> list[ModelResult]:
    """Run every staffing model and return results (pre-shrinkage)."""
    results: list[ModelResult] = []
    results.append(
        erlang_b_agents(calls_per_hour, aht_seconds, target_blocking)
    )
    results.append(
        erlang_b_with_retries_agents(
            calls_per_hour, aht_seconds, target_blocking, retry_probability
        )
    )
    results.append(
        erlang_c_agents(
            calls_per_hour,
            aht_seconds,
            target_service_level,
            target_answer_seconds,
        )
    )
    results.append(
        erlang_c_asa_agents(
            calls_per_hour, aht_seconds, target_asa_seconds
        )
    )
    results.append(
        erlang_a_agents(
            calls_per_hour,
            aht_seconds,
            avg_patience_seconds,
            target_service_level,
            target_answer_seconds,
        )
    )
    results.append(
        erlang_x_agents(
            calls_per_hour,
            aht_seconds,
            retry_probability,
            target_service_level,
            target_answer_seconds,
        )
    )
    results.append(
        engset_agents(
            calls_per_hour, aht_seconds, population, target_blocking
        )
    )
    results.append(
        max_utilization_agents(calls_per_hour, aht_seconds, target_utilization)
    )
    results.append(
        poisson_percentile_agents(calls_per_hour, aht_seconds)
    )
    results.append(
        poisson_service_level_agents(
            calls_per_hour,
            aht_seconds,
            target_service_level,
            target_answer_seconds,
        )
    )
    results.append(
        square_root_staffing(calls_per_hour, aht_seconds, target_utilization)
    )
    return results


# ---------------------------------------------------------------------------
# Shift / FTE scheduling (24/7 coverage)
# ---------------------------------------------------------------------------

# Predefined shift patterns.  `shifts_per_week` is the average number of
# shifts one FTE works per week over the pattern's cycle.  `shift_length_hours`
# is the length of each shift.
SHIFT_PATTERNS: dict[str, dict] = {
    "5x8": {
        "name": "5×8 (five 8-hour shifts)",
        "shift_length_hours": 8.0,
        "shifts_per_week": 5.0,
        "description": "Traditional 8-hour shifts, 5 days/week. 24/7 coverage needs 3 shifts/day.",
    },
    "4x10": {
        "name": "4×10 (four 10-hour shifts)",
        "shift_length_hours": 10.0,
        "shifts_per_week": 4.0,
        "description": "Four 10-hour shifts per week. 24/7 needs overlap between shifts.",
    },
    "4x12": {
        "name": "4×12 (four 12-hour shifts)",
        "shift_length_hours": 12.0,
        "shifts_per_week": 4.0,
        "description": "Four 12-hour shifts per week. Common in 24/7 PSAP operations.",
    },
    "pitman_12": {
        "name": "Pitman 2-3-2 (12-hour)",
        "shift_length_hours": 12.0,
        "shifts_per_week": 3.5,
        "description": "Rotating 2-3-2 12-hour pattern. ~3.5 shifts/week average over a 4-week cycle.",
    },
    "continental_8": {
        "name": "Continental (8-hour, rotating)",
        "shift_length_hours": 8.0,
        "shifts_per_week": 5.0,
        "description": "Rotating 8-hour pattern across morning / evening / night.",
    },
}

HOURS_PER_WEEK = 168.0  # 24 × 7


def list_shift_patterns() -> list[dict]:
    """Return all available shift patterns with metadata."""
    return [
        {
            "key": key,
            "name": val["name"],
            "shift_length_hours": val["shift_length_hours"],
            "shifts_per_week": val["shifts_per_week"],
            "description": val["description"],
        }
        for key, val in SHIFT_PATTERNS.items()
    ]


def fte_for_coverage(
    agents_required: int,
    shift_pattern: str = "4x12",
    shrinkage: float = 0.15,
    hours_per_week_per_fte: float = 40.0,
) -> Dict[str, float]:
    """Convert on-duty agents (positions) to FTEs for 24/7 coverage.

    `agents_required` is the number of positions that must be staffed at all
    times (e.g. the gross agent count from a staffing model).  The calculation
    determines how many FTEs are needed so that every hour of the week has
    `agents_required` people on duty, grossed up for shrinkage.

    Steps:
        1. slots_per_week   = 168 / shift_length        (shift-slots to fill)
        2. people_needed    = ceil(slots / shifts_per_wk) (bodies on roster)
        3. people_needed   *= 1 / (1 − shrinkage)         (cover breaks/training/QA)
        4. fte_per_person   = shift_length × shifts / 40
        5. total_FTEs       = people_needed × fte_per_person
    """
    if agents_required < 1:
        agents_required = 1

    pattern = SHIFT_PATTERNS.get(shift_pattern)
    if pattern is None:
        raise ValueError(f"Unknown shift pattern: {shift_pattern}")

    shift_length = pattern["shift_length_hours"]
    shifts_per_week = pattern["shifts_per_week"]

    # Slots that must be filled every week for one always-on position.
    slots_per_week = HOURS_PER_WEEK / shift_length

    # Bodies on the roster to fill those slots.
    people_needed = math.ceil(slots_per_week / shifts_per_week)

    # Gross up for shrinkage (breaks, training, QA, absenteeism).
    if 0.0 < shrinkage < 1.0:
        people_needed = math.ceil(people_needed / (1.0 - shrinkage))

    # FTE value of one rostered person under this pattern.
    scheduled_hours = shift_length * shifts_per_week
    fte_per_person = scheduled_hours / hours_per_week_per_fte

    # Total rostered people across all required positions.
    total_people = agents_required * people_needed
    total_ftes = total_people * fte_per_person

    return {
        "agents_required": float(agents_required),
        "shift_pattern": shift_pattern,
        "shift_length_hours": shift_length,
        "shifts_per_week": shifts_per_week,
        "scheduled_hours_per_week": scheduled_hours,
        "fte_per_person": fte_per_person,
        "people_needed_per_position": float(people_needed),
        "total_people": float(total_people),
        "shrinkage": shrinkage,
        "slots_per_week": slots_per_week,
        "total_ftes": total_ftes,
    }


def fte_comparison_all_patterns(
    agents_required: int,
    shrinkage: float = 0.15,
    hours_per_week_per_fte: float = 40.0,
) -> list[Dict[str, float]]:
    """Run FTE coverage for every shift pattern; useful for comparison."""
    results: list[Dict[str, float]] = []
    for key in SHIFT_PATTERNS:
        r = fte_for_coverage(agents_required, key, shrinkage, hours_per_week_per_fte)
        results.append(r)
    # Sort by total FTEs ascending (most efficient first).
    results.sort(key=lambda r: r["total_ftes"])
    return results
