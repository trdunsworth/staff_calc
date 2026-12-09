"""Pytest fixtures for staff_calc tests."""

from __future__ import annotations

from staff_calc.models import ModelResult


def make_result(
    name: str = "Test Model",
    agents: int = 5,
    details: dict | None = None,
) -> ModelResult:
    return ModelResult(
        name=name,
        agents=agents,
        details=details or {"offered_load_erlangs": 4.0, "utilization": 0.8},
    )
