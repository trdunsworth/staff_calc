"""Textual TUI for the staffing calculator."""

from __future__ import annotations

import csv
import subprocess
from pathlib import Path

from textual.app import App, ComposeResult
from textual.containers import Container, Horizontal, ScrollableContainer, Vertical
from textual.widgets import (
    Button,
    Checkbox,
    Footer,
    Header,
    Input,
    Label,
    Select,
    Static,
    TabbedContent,
    TabPane,
)
from textual.widget import Widget
from textual.reactive import reactive
from textual.message import Message
from textual.events import Click

from .models import (
    ModelResult,
    apply_shrinkage,
    agents_to_fte,
    erlang_a_agents,
    erlang_b_agents,
    erlang_c_agents,
    erlang_x_agents,
    fte_comparison_all_patterns,
    fte_for_coverage,
    list_shift_patterns,
    mmc_queue,
    poisson_percentile_agents,
    run_all_models,
    run_all_models_extended,
    square_root_staffing,
)
from .nena_layer import (
    CallClass,
    NENA_90_15,
    NENA_95_20,
    build_nena_plan,
    default_three_class_plan,
    plan_summary_markdown,
    staff_call_class,
    staff_dispatchers,
)
from .recommended_picker import (
    pick_for_all_models,
    pick_summary_markdown,
)


class ParameterCard(Container):
    """A labelled input field with a default value."""

    def __init__(
        self,
        label: str,
        default: str,
        input_id: str,
        placeholder: str | None = None,
    ) -> None:
        super().__init__(classes="param-card")
        self.label_text = label
        self.default_value = default
        self.input_id = input_id
        self.placeholder_text = placeholder

    def compose(self) -> ComposeResult:
        yield Label(self.label_text, classes="param-label")
        yield Input(
            value=self.default_value,
            id=self.input_id,
            placeholder=self.placeholder_text,
        )


class ResultsPanel(ScrollableContainer):
    """Displays calculation results as a markdown-ready table."""

    DEFAULT_CSS = """
    ResultsPanel {
        padding: 1 2;
    }
    .result-row {
        height: 3;
        padding: 0 1;
    }
    .result-name {
        width: 24;
        text-style: bold;
    }
    .result-agents {
        width: 10;
        text-align: right;
    }
    .result-detail {
        color: $text-muted;
    }
    """

    def compose(self) -> ComposeResult:
        yield Static("Run a calculation to see results.", id="results-placeholder")

    def show_results(
        self,
        results: list[ModelResult],
        shrinkage: float,
        fte_results: dict | None = None,
        net_max: int | None = None,
        gross_agents: int | None = None,
    ) -> None:
        self.remove_children()
        yield Label(
            f"Staffing Recommendations (shrinkage: {shrinkage:.0%})",
            classes="section-title",
        )
        yield Static(
            "| Model | Net Agents | Gross (w/ shrinkage) | Key Metric |",
            classes="result-row",
        )
        yield Static(
            "|---|---|---|---|", classes="result-row"
        )
        for r in results:
            gross = apply_shrinkage(r.agents, shrinkage)
            metric = self._metric(r)
            yield Static(
                f"| {r.name} | {r.agents} | {gross} | {metric} |",
                classes="result-row",
            )
        yield Static("")

        # Shift / FTE summary
        if fte_results is not None and net_max is not None:
            yield Label("Shift / FTE Coverage (24/7)", classes="section-title")
            yield Static(
                f"| Net max agents | Gross positions | Shift pattern | "
                f"FTE/person | People | Total FTEs |",
                classes="result-row",
            )
            yield Static(
                "|---|---|---|---|---|---|", classes="result-row"
            )
            yield Static(
                f"| {net_max} | {gross_agents} | "
                f"{fte_results['shift_pattern']} | "
                f"{fte_results['fte_per_person']:.1f} | "
                f"{fte_results['total_people']:.0f} | "
                f"{fte_results['total_ftes']:.1f} |",
                classes="result-row",
            )
            yield Static("")
            yield Static(
                f"Pattern: {fte_results['shift_pattern']} · "
                f"{fte_results['shift_length_hours']:.0f} hr shifts, "
                f"{fte_results['shifts_per_week']} shifts/wk · "
                f"{fte_results['scheduled_hours_per_week']:.0f} scheduled hrs/wk · "
                f"{fte_results['slots_per_week']:.0f} slots/wk per position",
                classes="result-detail",
            )
            yield Static("")

        yield Label("Model Details", classes="section-title")
        for r in results:
            yield Static(f"**{r.name}** — {r.agents} agents", classes="result-row")
            for k, v in r.details.items():
                yield Static(
                    f"  • {k}: {v:.4f}" if isinstance(v, float) else f"  • {k}: {v}",
                    classes="result-detail",
                )
            yield Static("")

    def show_nena_plan(self, plan, fte_hours: float) -> None:
        """Render a NENA staffing plan in the results panel."""
        from .nena_layer import plan_summary_markdown

        self.remove_children()
        for line in plan_summary_markdown(plan):
            if line.startswith("# "):
                yield Label(line[2:], classes="section-title")
            elif line.startswith("## "):
                yield Label(line[3:], classes="section-title")
            elif line.startswith("|") and not line.startswith("|---"):
                yield Static(line, classes="result-row")
            elif line.startswith("|---"):
                continue  # skip markdown separator rows
            elif line.startswith("- "):
                yield Static(line, classes="result-detail")
            else:
                yield Static(line)

    def show_pick(self, pick) -> None:
        """Render a recommended pick in the results panel."""
        from .recommended_picker import pick_summary_markdown

        self.remove_children()
        for line in pick_summary_markdown(pick):
            if line.startswith("# "):
                yield Label(line[2:], classes="section-title")
            elif line.startswith("## "):
                yield Label(line[3:], classes="section-title")
            elif line.startswith("|") and not line.startswith("|---"):
                yield Static(line, classes="result-row")
            elif line.startswith("|---"):
                continue
            elif line.startswith("- "):
                yield Static(line, classes="result-detail")
            else:
                yield Static(line)

    def _metric(self, r: ModelResult) -> str:
        d = r.details
        for key in ("service_level", "blocking_probability", "cdf_at_agents"):
            if key in d:
                v = d[key]
                return f"{key}: {v:.2%}" if isinstance(v, float) else str(v)
        if "utilization" in d:
            return f"utilization: {d['utilization']:.2%}"
        return "-"


class ModelTabs(TabbedContent):
    """Per-model detail tabs."""

    def compose(self) -> ComposeResult:
        with TabPane("Erlang B", id="tab-erlang-b"):
            yield Static("Erlang B details appear here.", id="detail-erlang-b")
        with TabPane("Erlang C", id="tab-erlang-c"):
            yield Static("Erlang C details appear here.", id="detail-erlang-c")
        with TabPane("Erlang A", id="tab-erlang-a"):
            yield Static("Erlang A details appear here.", id="detail-erlang-a")
        with TabPane("Erlang X", id="tab-erlang-x"):
            yield Static("Erlang X details appear here.", id="detail-erlang-x")
        with TabPane("Square Root", id="tab-sqrt"):
            yield Static("Square-root details appear here.", id="detail-sqrt")
        with TabPane("Poisson", id="tab-poisson"):
            yield Static("Poisson details appear here.", id="detail-poisson")


class StaffCalcApp(App[None]):
    """Main TUI application."""

    CSS = """
    Screen {
        layout: vertical;
    }
    #top-bar {
        height: 3;
        dock: top;
        layout: horizontal;
        padding: 0 1;
    }
    #params-panel {
        height: 18;
        padding: 0 2;
        border: solid $primary;
    }
    #params-panel Label {
        text-style: bold;
    }
    #actions {
        height: 3;
        align: center middle;
    }
    #results-panel {
        flex: 1;
        overflow-y: auto;
        border: solid $secondary;
        padding: 1 2;
    }
    .param-card {
        layout: horizontal;
        height: 3;
        width: 1fr;
    }
    .param-label {
        width: 26;
        text-align: right;
        padding-right: 1;
    }
    .section-title {
        text-style: bold;
        margin-top: 1;
    }
    """

    def compose(self) -> ComposeResult:
        yield Header()
        with Container(id="top-bar"):
            yield Label("StaffCalc", classes="app-title")
            yield Static("TUI Staffing Calculator", id="subtitle")
        with Container(id="params-panel"):
            yield Label("Input Parameters", classes="section-title")
            with Horizontal():
                yield ParameterCard(
                    "Calls per hour", "120", "input-calls", "e.g. 120"
                )
                yield ParameterCard(
                    "Avg handle time (sec)", "300", "input-aht", "e.g. 300"
                )
                yield ParameterCard(
                    "Avg patience (sec)", "120", "input-patience", "e.g. 120"
                )
            with Horizontal():
                yield ParameterCard(
                    "Target service level", "0.80", "input-sl", "e.g. 0.80"
                )
                yield ParameterCard(
                    "Target answer (sec)", "20", "input-ans", "e.g. 20"
                )
                yield ParameterCard(
                    "Target blocking", "0.01", "input-block", "e.g. 0.01"
                )
            with Horizontal():
                yield ParameterCard(
                    "Retry rate", "0.30", "input-retry", "e.g. 0.30"
                )
                yield ParameterCard(
                    "Shrinkage", "0.15", "input-shrink", "e.g. 0.15"
                )
                yield Checkbox("Apply shrinkage to all", id="chk-shrink", value=True)
            yield Label("Shift / FTE scheduling", classes="section-title")
            with Horizontal():
                yield Select(
                    options=[
                        (p["name"], p["key"])
                        for p in list_shift_patterns()
                    ],
                    value="4x12",
                    id="select-shift-pattern",
                    allow_blank=False,
                )
                yield ParameterCard(
                    "Hours per week per FTE", "40", "input-fte-hours", "e.g. 40"
                )
            yield Label("9-1-1 / NENA Plan", classes="section-title")
            with Horizontal():
                yield ParameterCard(
                    "Emergency calls/hr", "40", "input-nena-emerg-cph", "e.g. 40"
                )
                yield ParameterCard(
                    "Urgent calls/hr", "25", "input-nena-urgent-cph", "e.g. 25"
                )
                yield ParameterCard(
                    "Routine calls/hr", "15", "input-nena-routine-cph", "e.g. 15"
                )
            with Horizontal():
                yield ParameterCard(
                    "Emergency AHT (sec)", "240", "input-nena-emerg-aht", "e.g. 240"
                )
                yield ParameterCard(
                    "Urgent AHT (sec)", "180", "input-nena-urgent-aht", "e.g. 180"
                )
                yield ParameterCard(
                    "Routine AHT (sec)", "120", "input-nena-routine-aht", "e.g. 120"
                )
            with Horizontal():
                yield ParameterCard(
                    "Min agents (total)", "2", "input-nena-min-agents", "e.g. 2"
                )
                yield ParameterCard(
                    "NENA shrinkage", "0.25", "input-nena-shrink", "e.g. 0.25"
                )
                yield Button(
                    "Build NENA Plan", id="btn-nena", variant="default"
                )
            yield Label("Recommended Picker", classes="section-title")
            with Horizontal():
                yield Select(
                    options=[
                        ("Median", "median"),
                        ("Mean", "mean"),
                        ("75th percentile (p75)", "p75"),
                        ("Maximum", "max"),
                        ("Minimum", "min"),
                    ],
                    value="p75",
                    id="select-pick-method",
                    allow_blank=False,
                )
                yield ParameterCard(
                    "Min floor", "2", "input-pick-min-floor", "e.g. 2"
                )
                yield Button(
                    "Pick Recommendation", id="btn-pick", variant="default"
                )
            yield Label("Scenarios (CSV import)", classes="section-title")
            with Horizontal():
                yield Input(
                    value="scenarios.csv", id="input-csv",
                    placeholder="path to scenarios CSV",
                )
                yield Button("Load CSV", id="btn-load-csv", variant="default")
                yield Button(
                    "Compare scenarios", id="btn-compare", variant="default"
                )
                yield Static("0 loaded", id="scenario-count")
        with Horizontal(id="actions"):
            yield Button("Calculate", id="btn-calc", variant="primary")
            yield Button("Export Markdown", id="btn-export", variant="default")
            yield Button("Run Tests", id="btn-run-tests", variant="default")
            yield Static(id="status")
        yield ResultsPanel(id="results-panel")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-calc":
            self._calculate()
        elif event.button.id == "btn-export":
            self._export_markdown()
        elif event.button.id == "btn-load-csv":
            self._load_csv()
        elif event.button.id == "btn-compare":
            self._compare_scenarios()
        elif event.button.id == "btn-nena":
            self._build_nena_plan()
        elif event.button.id == "btn-pick":
            self._pick_recommendation()
        elif event.button.id == "btn-run-tests":
            self._run_tests()

    def _get_float(self, input_id: str) -> float | None:
        try:
            widget = self.query_one(f"#{input_id}", Input)
            return float(widget.value)
        except (ValueError, AttributeError):
            return None

    def _get_int(self, input_id: str) -> int | None:
        try:
            widget = self.query_one(f"#{input_id}", Input)
            return int(float(widget.value))
        except (ValueError, AttributeError):
            return None

    def _calculate(self) -> None:
        calls = self._get_float("input-calls")
        aht = self._get_float("input-aht")
        patience = self._get_float("input-patience")
        sl = self._get_float("input-sl")
        ans = self._get_int("input-ans")
        block = self._get_float("input-block")
        retry = self._get_float("input-retry")
        shrink = self._get_float("input-shrink")
        fte_hours = self._get_float("input-fte-hours")

        if None in (
            calls, aht, patience, sl, ans, block, retry, shrink, fte_hours
        ):
            self._set_status("Please fix invalid inputs.", error=True)
            return

        apply = self.query_one("#chk-shrink", Checkbox).value
        shift_pattern = self.query_one("#select-shift-pattern", Select).value

        results = run_all_models(
            calls_per_hour=calls,
            aht_seconds=aht,
            avg_patience_seconds=patience,
            target_service_level=sl,
            target_answer_seconds=ans,
            target_blocking=block,
            retry_rate=retry,
            shrinkage=shrink,
        )

        # Use the maximum gross agent count across all models as the
        # positions-needed baseline (conservative for 9-1-1 coverage).
        net_max = max(r.agents for r in results)
        gross_agents = apply_shrinkage(net_max, shrink) if apply else net_max

        fte_results = fte_for_coverage(
            agents_required=gross_agents,
            shift_pattern=shift_pattern,
            shrinkage=shrink,
            hours_per_week_per_fte=fte_hours,
        )

        panel = self.query_one("#results-panel", ResultsPanel)
        panel.show_results(
            results,
            shrinkage=shrink if apply else 0.0,
            fte_results=fte_results,
            net_max=net_max,
            gross_agents=gross_agents,
        )
        self._set_status(
            f"Calculated {len(results)} models · {gross_agents} gross positions · "
            f"{fte_results['total_ftes']:.1f} FTEs ({shift_pattern})"
        )

    def _set_status(self, msg: str, error: bool = False) -> None:
        status = self.query_one("#status", Static)
        status.update(msg)
        status.styles.color = "red" if error else "green"

    def _build_nena_plan(self) -> None:
        emerg_cph = self._get_float("input-nena-emerg-cph")
        urgent_cph = self._get_float("input-nena-urgent-cph")
        routine_cph = self._get_float("input-nena-routine-cph")
        emerg_aht = self._get_float("input-nena-emerg-aht")
        urgent_aht = self._get_float("input-nena-urgent-aht")
        routine_aht = self._get_float("input-nena-routine-aht")
        min_agents = self._get_int("input-nena-min-agents")
        shrink = self._get_float("input-nena-shrink")
        fte_hours = self._get_float("input-fte-hours")

        if None in (
            emerg_cph, urgent_cph, routine_cph,
            emerg_aht, urgent_aht, routine_aht,
            min_agents, shrink, fte_hours,
        ):
            self._set_status("Please fix invalid NENA inputs.", error=True)
            return

        shift_pattern = self.query_one("#select-shift-pattern", Select).value

        plan = default_three_class_plan(
            emergency_cph=emerg_cph,
            urgent_cph=urgent_cph,
            routine_cph=routine_cph,
            emergency_aht=emerg_aht,
            urgent_aht=urgent_aht,
            routine_aht=routine_aht,
            shrinkage=shrink,
            min_agents_total=min_agents,
            shift_pattern=shift_pattern,
        )

        panel = self.query_one("#results-panel", ResultsPanel)
        panel.show_nena_plan(plan, fte_hours)
        self.nena_plan = plan
        self._set_status(
            f"NENA plan: {plan.total_net_agents} net agents · "
            f"{plan.total_gross_agents} gross positions · "
            f"{plan.total_ftes:.1f} FTEs · "
            f"90/15: {'MET' if plan.meets_nena_90_15 else 'NOT MET'} · "
            f"95/20: {'MET' if plan.meets_nena_95_20 else 'NOT MET'}"
        )

    def _pick_recommendation(self) -> None:
        calls = self._get_float("input-calls")
        aht = self._get_float("input-aht")
        patience = self._get_float("input-patience")
        sl = self._get_float("input-sl")
        ans = self._get_int("input-ans")
        block = self._get_float("input-block")
        retry = self._get_float("input-retry")
        shrink = self._get_float("input-shrink")
        min_floor = self._get_int("input-pick-min-floor")

        if None in (
            calls, aht, patience, sl, ans, block, retry, shrink, min_floor
        ):
            self._set_status("Please fix invalid inputs.", error=True)
            return

        method = self.query_one("#select-pick-method", Select).value

        pick = pick_for_all_models(
            calls_per_hour=calls,
            aht_seconds=aht,
            avg_patience_seconds=patience,
            target_service_level=sl,
            target_answer_seconds=ans,
            target_blocking=block,
            target_asa_seconds=20.0,
            target_utilization=0.85,
            retry_probability=retry,
            population=500,
            method=method,
            min_floor=min_floor,
            shrinkage=shrink,
        )

        panel = self.query_one("#results-panel", ResultsPanel)
        panel.show_pick(pick)
        self.recommended_pick = pick
        self._set_status(
            f"Recommended: {pick.recommended_agents} agents ({pick.method}) · "
            f"gross {pick.gross_agents} · consensus {pick.consensus_level:.0%}"
        )

    # ------------------------------------------------------------------
    # Test runner (run pytest from within the TUI)
    # ------------------------------------------------------------------

    def _run_tests(self) -> None:
        """Run the pytest suite in a background thread and show results."""
        self._set_status("Running tests...", error=False)
        panel = self.query_one("#results-panel", ResultsPanel)
        panel.remove_children()
        panel.mount(Label("Running test suite...", classes="section-title"))

        def worker() -> None:
            result = subprocess.run(
                ["uv", "run", "pytest"],
                capture_output=True,
                text=True,
                cwd=".",
            )
            self.call_from_thread(self._show_test_results, result)

        self.run_worker(worker, thread=True)

    def _show_test_results(self, result: subprocess.CompletedProcess) -> None:
        """Render pytest output into the results panel."""
        panel = self.query_one("#results-panel", ResultsPanel)
        panel.remove_children()

        passed = result.returncode == 0
        status_word = "PASSED" if passed else "FAILED"
        panel.mount(
            Label(f"Test Results — {status_word}", classes="section-title")
        )
        panel.mount(
            Static(
                f"Exit code: {result.returncode}",
                classes="result-row",
            )
        )

        if result.stdout:
            panel.mount(Label("Standard output", classes="section-title"))
            # Show the tail of the output (most relevant lines first).
            for line in result.stdout.splitlines()[-60:]:
                panel.mount(Static(line, classes="result-detail"))

        if result.stderr:
            panel.mount(Label("Standard error", classes="section-title"))
            for line in result.stderr.splitlines()[-30:]:
                panel.mount(Static(line, classes="result-detail"))

        if not result.stdout and not result.stderr:
            panel.mount(Static("(no output)", classes="result-detail"))

        self._set_status(
            f"Tests {status_word.lower()} (exit {result.returncode})",
            error=not passed,
        )

    def _export_markdown(self) -> None:
        nena_plan = getattr(self, "nena_plan", None)
        scenarios = getattr(self, "scenarios", []) or []
        if scenarios:
            apply = self.query_one("#chk-shrink", Checkbox).value
            lines = self._comparison_markdown(
                scenarios, apply_shrink=apply
            )
            path = Path("scenario_comparison.md")
        elif nena_plan is not None:
            lines = plan_summary_markdown(nena_plan)
            path = Path("staffing_recommendation.md")
        elif getattr(self, "recommended_pick", None) is not None:
            lines = pick_summary_markdown(self.recommended_pick)
            path = Path("staffing_recommendation.md")
        else:
            calls = self._get_float("input-calls") or 0
            aht = self._get_float("input-aht") or 0
            patience = self._get_float("input-patience") or 120
            sl = self._get_float("input-sl") or 0.8
            ans = self._get_int("input-ans") or 20
            block = self._get_float("input-block") or 0.01
            retry = self._get_float("input-retry") or 0.3
            shrink = self._get_float("input-shrink") or 0.15
            fte_hours = self._get_float("input-fte-hours") or 40.0
            apply = self.query_one("#chk-shrink", Checkbox).value
            shift_pattern = self.query_one("#select-shift-pattern", Select).value

            results = run_all_models_extended(
                calls_per_hour=calls,
                aht_seconds=aht,
                avg_patience_seconds=patience,
                target_service_level=sl,
                target_answer_seconds=ans,
                target_blocking=block,
                target_asa_seconds=20.0,
                target_utilization=0.85,
                retry_probability=retry,
                population=500,
                shrinkage=shrink,
            )

            net_max = max(r.agents for r in results)
            gross_agents = apply_shrinkage(net_max, shrink) if apply else net_max
            fte_results = fte_for_coverage(
                agents_required=gross_agents,
                shift_pattern=shift_pattern,
                shrinkage=shrink,
                hours_per_week_per_fte=fte_hours,
            )

            lines = self._markdown(
                results,
                shrinkage=shrink if apply else 0.0,
                fte_results=fte_results,
                net_max=net_max,
                gross_agents=gross_agents,
            )
            path = Path("staffing_recommendation.md")
        path.write_text("\n".join(lines), encoding="utf-8")
        self._set_status(f"Exported to {path}")

    def _markdown(
        self,
        results: list[ModelResult],
        shrinkage: float,
        fte_results: dict | None = None,
        net_max: int | None = None,
        gross_agents: int | None = None,
    ) -> list[str]:
        lines: list[str] = []
        lines.append("# Staffing Recommendations")
        lines.append("")
        lines.append(f"- Shrinkage applied: {shrinkage:.0%}")
        lines.append("")
        lines.append("## Summary")
        lines.append("")
        lines.append("| Model | Net Agents | Gross (w/ shrinkage) | Key Metric |")
        lines.append("|---|---|---|---|")
        for r in results:
            gross = apply_shrinkage(r.agents, shrinkage)
            metric = self._metric_of(r)
            lines.append(f"| {r.name} | {r.agents} | {gross} | {metric} |")
        lines.append("")

        # Shift / FTE section
        if fte_results is not None and net_max is not None:
            lines.append("## Shift / FTE Coverage (24/7)")
            lines.append("")
            lines.append(
                f"- Net max agents: **{net_max}**  |  "
                f"Gross positions: **{gross_agents}**  |  "
                f"Shift pattern: **{fte_results['shift_pattern']}**"
            )
            lines.append(
                f"- FTE per person: {fte_results['fte_per_person']:.1f}  |  "
                f"People needed: {fte_results['total_people']:.0f}  |  "
                f"Total FTEs: **{fte_results['total_ftes']:.1f}**"
            )
            lines.append(
                f"- {fte_results['shift_length_hours']:.0f}-hour shifts, "
                f"{fte_results['shifts_per_week']} shifts/week, "
                f"{fte_results['scheduled_hours_per_week']:.0f} scheduled hours/week"
            )
            lines.append("")

        lines.append("## Model Details")
        lines.append("")
        for r in results:
            lines.append(f"### {r.name}")
            lines.append(f"- Recommended agents: **{r.agents}**")
            for k, v in r.details.items():
                if isinstance(v, float):
                    lines.append(f"- {k}: {v:.4f}")
                else:
                    lines.append(f"- {k}: {v}")
            lines.append("")
        return lines

    def _metric_of(self, r: ModelResult) -> str:
        d = r.details
        for key in ("service_level", "blocking_probability", "cdf_at_agents"):
            if key in d:
                v = d[key]
                return f"{key}: {v:.2%}" if isinstance(v, float) else str(v)
        if "utilization" in d:
            return f"utilization: {d['utilization']:.2%}"
        return "-"

    # ------------------------------------------------------------------
    # CSV scenario import + multi-scenario comparison
    # ------------------------------------------------------------------

    def _load_csv(self) -> None:
        path = Path(self.query_one("#input-csv", Input).value)
        scenarios: list[dict] = []
        if not path.exists():
            self._set_status(f"CSV not found: {path}", error=True)
            self.query_one("#scenario-count", Static).update("0 loaded")
            self.scenarios = []
            return
        try:
            with path.open(newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    scenarios.append(self._parse_scenario_row(row))
        except Exception as exc:  # noqa: BLE001
            self._set_status(f"Failed to read CSV: {exc}", error=True)
            self.query_one("#scenario-count", Static).update("0 loaded")
            self.scenarios = []
            return
        self.scenarios = scenarios
        self.query_one("#scenario-count", Static).update(
            f"{len(scenarios)} loaded"
        )
        self._set_status(f"Loaded {len(scenarios)} scenarios from {path.name}")

    @staticmethod
    def _parse_scenario_row(row: dict) -> dict:
        def num(key, default, cast=float):
            try:
                return cast(row[key])
            except (KeyError, ValueError, TypeError):
                return default
        return {
            "name": row.get("name") or f"scenario_{abs(hash(tuple(row.items()))) % 10000}",
            "calls_per_hour": num("calls_per_hour", 120.0),
            "aht_seconds": num("aht_seconds", 300.0),
            "avg_patience_seconds": num("avg_patience_seconds", 120.0),
            "target_service_level": num("target_service_level", 0.80),
            "target_answer_seconds": num("target_answer_seconds", 20, int),
            "target_blocking": num("target_blocking", 0.01),
            "target_asa_seconds": num("target_asa_seconds", 20.0),
            "target_utilization": num("target_utilization", 0.85),
            "retry_probability": num("retry_probability", 0.50),
            "population": num("population", 500, int),
            "shrinkage": num("shrinkage", 0.15),
        }

    def _compare_scenarios(self) -> None:
        scenarios = getattr(self, "scenarios", []) or []
        if not scenarios:
            self._set_status(
                "No scenarios loaded. Load a CSV first.", error=True
            )
            return
        apply = self.query_one("#chk-shrink", Checkbox).value
        panel = self.query_one("#results-panel", ResultsPanel)
        panel.remove_children()
        panel.mount(
            Label(
                f"Scenario Comparison — {len(scenarios)} scenarios",
                classes="section-title",
            )
        )
        per_scenario = []
        for s in scenarios:
            params = {k: v for k, v in s.items() if k != "name"}
            results = run_all_models_extended(**params)
            per_scenario.append((s["name"], results, s["shrinkage"]))
        base_names = [r.name for r in per_scenario[0][1]]
        # Header row
        header = "| Model | " + " | ".join(n for n, _, _ in per_scenario) + " |"
        panel.mount(Static(header, classes="result-row"))
        panel.mount(
            Static("|---|" + "|".join("---" for _ in per_scenario) + "|", classes="result-row")
        )
        for mname in base_names:
            cells = []
            for name, results, shrink in per_scenario:
                r = next((x for x in results if x.name == mname), None)
                agents = r.agents if r else "-"
                if apply and isinstance(agents, int):
                    agents = apply_shrinkage(agents, shrink)
                cells.append(str(agents))
            row = "| " + mname + " | " + " | ".join(cells) + " |"
            panel.mount(Static(row, classes="result-row"))
        panel.mount(Static(""))
        panel.mount(
            Label("Per-scenario details", classes="section-title")
        )
        for name, results, shrink in per_scenario:
            panel.mount(
                Static(
                    f"**{name}** (shrinkage {shrink:.0%})",
                    classes="result-row",
                )
            )
            for r in results:
                panel.mount(
                    Static(
                        f"{r.name} — {r.agents} agents",
                        classes="result-row",
                    )
                )
                for k, v in r.details.items():
                    text = (
                        f"  • {k}: {v:.4f}"
                        if isinstance(v, float)
                        else f"  • {k}: {v}"
                    )
                    panel.mount(Static(text, classes="result-detail"))
            panel.mount(Static(""))
        self._set_status(
            f"Compared {len(scenarios)} scenarios across {len(base_names)} models"
        )

    def _comparison_markdown(
        self, scenarios: list[dict], apply_shrink: bool = True
    ) -> list[str]:
        per_scenario = []
        for s in scenarios:
            params = {k: v for k, v in s.items() if k != "name"}
            results = run_all_models_extended(**params)
            per_scenario.append((s["name"], results, s["shrinkage"]))
        base_names = [r.name for r in per_scenario[0][1]]
        lines: list[str] = []
        lines.append("# Staffing Scenario Comparison")
        lines.append("")
        lines.append(
            f"- Scenarios: {len(scenarios)}  |  Shrinkage applied: {apply_shrink}"
        )
        lines.append("")
        lines.append("## Summary (net agents per model)")
        lines.append("")
        lines.append("| Model | " + " | ".join(n for n, _, _ in per_scenario) + " |")
        lines.append("|---|" + "|".join("---" for _ in per_scenario) + "|")
        for mname in base_names:
            cells = []
            for name, results, shrink in per_scenario:
                r = next((x for x in results if x.name == mname), None)
                agents = r.agents if r else "-"
                if apply_shrink and isinstance(agents, int):
                    agents = apply_shrinkage(agents, shrink)
                cells.append(str(agents))
            lines.append("| " + mname + " | " + " | ".join(cells) + " |")
        lines.append("")
        lines.append("## Per-scenario details")
        lines.append("")
        for name, results, shrink in per_scenario:
            lines.append(f"### {name} (shrinkage {shrink:.0%})")
            lines.append("")
            for r in results:
                lines.append(f"- **{r.name}**: {r.agents} agents")
                for k, v in r.details.items():
                    if isinstance(v, float):
                        lines.append(f"  - {k}: {v:.4f}")
                    else:
                        lines.append(f"  - {k}: {v}")
            lines.append("")
        return lines

    def _export_markdown(self) -> None:
        scenarios = getattr(self, "scenarios", []) or []
        if scenarios:
            apply = self.query_one("#chk-shrink", Checkbox).value
            lines = self._comparison_markdown(
                scenarios, apply_shrink=apply
            )
            path = Path("scenario_comparison.md")
        else:
            calls = self._get_float("input-calls") or 0
            aht = self._get_float("input-aht") or 0
            patience = self._get_float("input-patience") or 120
            sl = self._get_float("input-sl") or 0.8
            ans = self._get_int("input-ans") or 20
            block = self._get_float("input-block") or 0.01
            retry = self._get_float("input-retry") or 0.3
            shrink = self._get_float("input-shrink") or 0.15
            apply = self.query_one("#chk-shrink", Checkbox).value
            results = run_all_models(
                calls_per_hour=calls,
                aht_seconds=aht,
                avg_patience_seconds=patience,
                target_service_level=sl,
                target_answer_seconds=ans,
                target_blocking=block,
                retry_rate=retry,
                shrinkage=shrink,
            )
            lines = self._markdown(results, shrinkage=shrink if apply else 0.0)
            path = Path("staffing_recommendation.md")
        path.write_text("\n".join(lines), encoding="utf-8")
        self._set_status(f"Exported to {path}")


def main() -> None:
    StaffCalcApp().run()


if __name__ == "__main__":
    main()
